"""Replay the accepted V89 snapshot; derive past-only lag-one research features.

The archived report dates and actual capture timestamps are distinct. No
historical point-in-time admission, imputation, fit, or live prediction.
"""
import argparse
from collections import Counter
from datetime import datetime, time, timezone
from decimal import Decimal
import hashlib
import hmac
import json
from pathlib import Path
import shutil
from scripts import v89_credit_history_quality as q
from scripts.v51_continuation_seed import _is_reparse, secret_from_key
from scripts.v51_next_lagged_chip import MAX_STATE, seal, open_state
from scripts.v67_validation_research_bounds import require

V88=q.v88
PARENT="v89-quality-20261203-134140-931"
FIELDS=q.NAMES["credit"]+q.NAMES["sbl"]
EXPECTED={"complete_dates":53,"authenticated_sources":212,"partial_dates":0,
          "reference_stock_day_slots":75737,"quarantined_source_stock_days":19238,
          "daily_mask_archive_bytes":3383817,
          "all_nine_retained_by_market":{"twse":30198,"tpex":15543}}
EXPECTED_TOTALS={"raw_numeric":558301,"retained_numeric":550318,"masked_numeric":7983}
EXPECTED_TRANSITIONS={"MATCH":179694,"DIFFERENT":979,"MISSING_ENDPOINT":25103}
GOOD_PREFIX=("DAILY_","PREV_TRANSITION_","NO_PARSED_ROW","CROSS_SOURCE_OTHER_DIFFERENCE")

def past_only(masks):
    result={}
    for k,reasons in masks.items():
        kept=set()
        for reason in reasons:
            if reason.startswith("NEXT_TRANSITION_"):
                continue
            require(reason.startswith(GOOD_PREFIX),"MASK_REASON")
            kept.add(reason)
        if kept:
            result[k]=kept
    return result

def stamp_before(value,cutoff):
    dt=datetime.fromisoformat(value)
    require(dt.utcoffset() is not None and dt<=datetime.now(timezone.utc),"CAPTURE_TIME")
    return dt<=cutoff

def features(rows,masks,roster):
    output=[]
    counts=Counter()
    for sid,m in sorted(roster.items(),key=lambda item:(item[1],item[0])):
        vals=[]
        for k in V88.KINDS:
            row=rows[m,k].get(sid)
            family=row["values"] if row is not None and not masks.get((m,sid,k)) else [None]*len(q.NAMES[k])
            require(len(family)==len(q.NAMES[k]),"FACTOR_WIDTH")
            require(all(x is None or (isinstance(x,str) and Decimal(x).is_finite()) for x in family),"FACTOR_VALUE")
            vals.extend(family)
        for f,x in zip(FIELDS,vals,strict=True):
            counts[f]+=int(x is not None)
        if any(x is not None for x in vals):
            output.append({"market":m,"stock_id":sid,"values":vals})
    return output,dict(counts)

def parent_report(root,cal):
    folder=root/PARENT
    raw=V88.v85.safe_read(folder/"report.json",2*1024**2)
    report=json.loads(raw)
    require(report["status"]=="V89_CREDIT_HISTORY_QUALITY_COMPLETE"
            and all(report.get(k)==v for k,v in EXPECTED.items())
            and all(sum(report[k].values())==v for k,v in EXPECTED_TOTALS.items())
            and report["model_release"]=="BLOCKED" and report["approved_training_rows"]==0
            and report["trade_authorized"] is False,"V89_PARENT_SCOPE")
    counts=Counter()
    for k,n in report["transition_counts"].items():
        counts[k.rsplit("/",1)[1]]+=n
    require(dict(counts)==EXPECTED_TRANSITIONS,"V89_PARENT_TRANSITIONS")
    dates=[r["date"] for r in report["daily"]]
    require(len(dates)==53 and dates==sorted(set(dates)) and set(dates)<=set(cal),"V89_DATES")
    require(sum(r["bytes"] for r in report["daily"])==EXPECTED["daily_mask_archive_bytes"],"V89_BYTES")
    return folder,report,hashlib.sha256(raw).hexdigest()

def replay_day(folder,expected,d,rows,receipts,masks,cross,arith,prev_ok,next_ok,roster,key):
    stats=q.coverage(rows,masks,roster)
    require(expected["date"]==d and expected["sources"]==receipts
            and expected["previous_reference_checked"]==prev_ok and expected["next_reference_checked"]==next_ok
            and expected["same_date_cross_source"]==cross and expected["arithmetic"]==arith
            and all(expected.get(k)==v for k,v in stats.items()),"V89_REPORT_PARITY")
    raw=V88.v85.safe_read(folder/(d+".v51seed"),MAX_STATE+100)
    require(len(raw)==expected["bytes"] and hashlib.sha256(raw).hexdigest()==expected["archive_sha256"],"V89_MASK_PIN")
    obj=open_state(raw,key)
    want={"schema":"V89_DAILY_RESEARCH_MASK_V1","research_only":True,"report_date":d,
          "sources":receipts,"previous_reference_checked":prev_ok,"next_reference_checked":next_ok,
          "masks":[[m,s,k,sorted(rs)] for (m,s,k),rs in sorted(masks.items())],
          "coverage":stats,"same_date_cross_source":cross,"arithmetic":arith}
    require(obj==want,"V89_MASK_REPLAY")
    return stats

def run(root,supplement,secret,out):
    cal=list(V88.load_frozen_calendar(root,supplement))
    require(len(cal)==1216 and cal==sorted(set(cal)),"CALENDAR")
    next_day=dict(zip(cal,cal[1:]))
    roster=V88.roster_from_archive(root,secret)
    require(len(roster)==1429 and sum(m=="twse" for m in roster.values())==901
            and not {"1589","1808"}&set(roster),"ROSTER")
    folder,parent,parent_sha=parent_report(root,cal)
    expected={r["date"]:r for r in parent["daily"]}
    done={(d,m,k) for d in expected for m in V88.MARKETS for k in V88.KINDS}
    known=V88.seeds(root,secret,roster)
    store=root/V88.STORE
    require(store.is_dir() and not _is_reparse(store),"STORE")
    maskkey=hmac.digest(secret,b"V89 daily history research mask v1","sha256")
    outputkey=hmac.digest(secret,b"V90 lagged credit research v1","sha256")
    key=V88.key_for(secret)
    lock=store/"RUN_LOCK"
    lock.mkdir(exist_ok=False)
    try:
        out.mkdir(exist_ok=False)
        used=0
        totals=Counter()
        lag_counts=Counter()
        recovered=Counter()
        observed=Counter()
        def loader(d):
            return q.load_day(d,done,known,store,key,roster)
        def saver(d,rows,receipts,masks,cross,arith,prev_ok,next_ok):
            nonlocal used
            old=replay_day(folder,expected[d],d,rows,receipts,masks,cross,arith,prev_ok,next_ok,roster,maskkey)
            causal=past_only(masks)
            new=q.coverage(rows,causal,roster)
            for f in FIELDS:
                require(new["retained_numeric"][f]>=old["retained_numeric"][f],"MASK_MONOTONIC")
                recovered[f]+=new["retained_numeric"][f]-old["retained_numeric"][f]
            totals["all_nine_past_only"]+=sum(new["all_nine_retained_by_market"].values())
            totals["past_only_masked_source_stock_days"]+=len(causal)
            totals["past_only_numeric"]+=sum(new["retained_numeric"].values())
            signal=next_day.get(d)
            if signal is None:
                totals["no_next_reference_session"]+=1
                return {"source_date":d,"signal_date":None,"status":"NO_NEXT_REFERENCE_SESSION"}
            cutoff=datetime.combine(datetime.fromisoformat(signal).date(),time(13,30),tzinfo=V88.v84.credit.TW)
            availability={k:stamp_before(r["captured_at_utc"],cutoff) for k,r in receipts.items()}
            observed["source_receipts_by_cutoff"]+=sum(availability.values())
            observed["source_receipts_checked"]+=len(availability)
            observed["all_four_by_cutoff_dates"]+=int(all(availability.values()))
            values,numeric=features(rows,causal,roster)
            require(numeric==new["retained_numeric"],"FACTOR_COUNT_PARITY")
            lag_counts.update(numeric)
            totals["lagged_candidate_stock_days"]+=len(values)
            totals["lagged_all_nine_stock_days"]+=sum(all(x is not None for x in r["values"]) for r in values)
            payload={"schema":"V90_LAGGED_CREDIT_RESEARCH_V1","research_only":True,"source_date":d,
                     "hypothetical_signal_date":signal,"assumed_signal_cutoff":cutoff.isoformat(),
                     "source_receipts":receipts,"source_receipts_observed_by_cutoff":availability,
                     "past_reference_checked":prev_ok,"historical_publication_time_verified":False,
                     "target_date_roster_verified":False,"approved_training_rows":0,
                     "fields":list(FIELDS),"rows":values,"sealed_at_utc":datetime.now(timezone.utc).isoformat()}
            require(used+MAX_STATE+100<=q.OUTPUT_CAP and shutil.disk_usage(out).free>=V88.MIN_FREE+MAX_STATE+100,"STORAGE_GATE")
            p=out/(d+".v51seed")
            sha=seal(p,outputkey,payload)
            raw=V88.v85.safe_read(p,MAX_STATE+100)
            require(hashlib.sha256(raw).hexdigest()==sha and open_state(raw,outputkey)==payload,"OUTPUT_REPLAY")
            used+=len(raw)
            print("V90",d,signal,"CANDIDATES",len(values),flush=True)
            return {"source_date":d,"signal_date":signal,"status":"HYPOTHETICAL_LAG1_CANDIDATES",
                    "archive_sha256":sha,"bytes":len(raw),"numeric_counts":numeric,
                    "actual_source_receipts_observed_by_cutoff":sum(availability.values()),
                    "previous_reference_checked":prev_ok}
        daily,links,pilot,partial=q.audit(cal,done,loader,saver,roster)
        require(len(daily)==53 and links==parent["transition_counts"] and partial==0
                and pilot==parent["v85_twse_transition_parity"],"V89_FULL_REPLAY")
        result={"status":"V90_LAGGED_CREDIT_RESEARCH_COMPLETE","v89_report_sha256":parent_sha,
                "v89_complete_dates_replayed":len(daily),"v89_source_receipts_replayed":len(done),
                "hypothetical_signal_dates":sum(x["signal_date"] is not None for x in daily),
                "past_only_recovered_numeric_by_factor":dict(recovered),"lagged_numeric_counts":dict(lag_counts),
                **dict(totals),"observed_timing":dict(observed),"output_archive_bytes":used,
                "next_day_research_masks_not_used_as_features":True,"lag1_does_not_certify_historical_availability":True,
                "historical_publication_time_verified":False,"target_dates_roster_verified":False,
                "units_independently_verified":False,"historical_five_year_coverage_verified":False,
                "approved_training_rows":0,"approved_total_return_rows":0,"model_fit_runs":0,
                "actual_predictions_issued":0,"model_release":"BLOCKED","trade_authorized":False,
                "raw_sources_modified":False,"no_missing_imputation":True,
                "http_requests":0,"production_neon_writes":0,"line_messages_sent":0}
        V88.v84.write_json(out/"report.json",{**result,"daily":daily})
        return result
    finally:
        lock.rmdir()

def main():
    p=argparse.ArgumentParser(description=__doc__)
    for name in ("root","calendar-supplement","vault","output"):
        p.add_argument("--"+name,type=Path,required=True)
    a=p.parse_args()
    root,out=a.root.absolute(),a.output.absolute()
    require(out.parent==root and out.name.startswith("v90-lagged-") and not out.exists() and not out.is_symlink()
            and not any(_is_reparse(x) or not x.is_dir() or (x/".git").exists() for x in (root,*root.parents)),"PRIVATE_OUTPUT")
    from scripts.twse_archive_key_vault import load_archive_key_hex
    secret=secret_from_key(load_archive_key_hex(a.vault))
    try:
        result=run(root,a.calendar_supplement.absolute(),secret,out)
    finally:
        del secret
    print(json.dumps(result,ensure_ascii=False,indent=2,allow_nan=False))
    print(out/"report.json")

if __name__=="__main__":
    main()
