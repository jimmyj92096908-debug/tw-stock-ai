"""V85 offline replay of V84 and conservative transition quarantine.
No cause inference, source repair, retrieval, or training admission.
All stock-level evidence stays inside the local encrypted output.
"""
import argparse
from collections import Counter
from datetime import datetime,timezone
import hashlib
import hmac
import json
from pathlib import Path
from scripts import v84_twse_credit_sbl_history_pilot as v84
from scripts.v51_issuer_depth import load_frozen_calendar
from scripts.v51_tdcc_probe import roster_from_archive
from scripts.v51_continuation_seed import _is_reparse,read_bounded,secret_from_key
from scripts.v51_next_lagged_chip import seal,open_state,MAX_STATE
from scripts.v51_daily_bundle import file_meta
from scripts.v67_validation_research_bounds import require

PARENT="v84-twse-history-pilot-20261203-050316-403.v51seed"
PIN="e7018cfa86230bef339afc9cacea3d073a807a82bb8684b3092cf0b43e6012d6"
SIZE=2403035
PAIRS={"credit":(("current_margin","previous_margin"),("current_short","previous_short")),
       "sbl":(("balance","previous"),)}
EXPECTED={"current_margin":{"MATCH":3551,"DIFFERENT":37,"MISSING_ENDPOINT":16},
          "current_short":{"MATCH":3587,"DIFFERENT":1,"MISSING_ENDPOINT":16},
          "balance":{"MATCH":3592,"MISSING_ENDPOINT":12}}
EXPECTED_DIFF=[(34,1),(2,0),(0,0),(1,0)]
FLAGS=("historical_five_year_coverage_verified","historical_publication_time_verified",
       "independent_time_verified","units_independently_verified","target_dates_roster_verified","trade_authorized")

def safe_read(path,limit):
    require(not any(_is_reparse(x) for x in (path,*path.parents)),"SOURCE_REPARSE")
    return read_bounded(path,limit)

def read_json(path):
    return json.loads(safe_read(path,256*1024).decode("utf-8-sig"))

def index(rows):
    result={r["stock_id"]:r for r in rows}
    require(len(result)==len(rows),"DUPLICATE_IDENTITY")
    return result

def replay_batch(folder,receipt,batch,roster):
    d,k=receipt["date"],receipt["kind"]
    require(d in v84.DATES and k in v84.KINDS and (batch["date"],batch["kind"])==(d,k),"BATCH_SCOPE")
    url,params=v84.job(k,d)
    require(receipt["url"]==url and receipt["params"]==params and receipt["status"]=="PARSED","RECEIPT_SCOPE")
    stamp=datetime.fromisoformat(receipt["captured_at_utc"])
    require(stamp.utcoffset() is not None and stamp.astimezone(v84.credit.TW).date().isoformat()>d,"RECEIPT_TIME")
    name=d+"-"+k
    require(read_json(folder/(name+".receipt.json"))==receipt,"RECEIPT_PARITY")
    raw=safe_read(folder/(name+".json"),v84.credit.MAX)
    require(len(raw)==receipt["bytes"] and hashlib.sha256(raw).hexdigest()==receipt["sha256"],"RAW_PIN")
    rows,stats=v84.parse(k,raw,d,roster)
    require(rows==batch["rows"] and all(receipt.get(x)==y for x,y in stats.items()),"PARSE_PARITY")
    source={}
    for r in v84.details(k,raw,d):
        sid=r[0].strip()
        if roster.get(sid)=="twse":
            require(sid not in source,"RAW_DUPLICATE")
            source[sid]=r
    require(len(source)==stats["matched"],"RAW_ROSTER_PARITY")
    return rows,source

def endpoint(row,raw,field):
    value=row.get(field) if row is not None else None
    return {"value":value,"state":"NUMERIC" if value is not None else
            "NO_SOURCE_ROW" if raw is None else "ROW_QUARANTINED" if row is None else "MISSING_VALUE",
            "raw_row":raw}

def short_cross(credit_value,sbl_raw,offset):
    # Same-date source comparison only; a 1000x match is not unit certification.
    if sbl_raw is None or credit_value is None:
        return "MISSING_ENDPOINT"
    try:
        value=v84.credit.integer(sbl_raw[offset])
    except (ValueError,IndexError):
        return "INVALID_SBL_VALUE"
    if value is None:
        return "MISSING_ENDPOINT"
    if credit_value==value==0:
        return "BOTH_ZERO"
    if credit_value>0 and value==1000*credit_value:
        return "SBL_1000_TIMES_CREDIT"
    return "OTHER_DIFFERENCE"

def transitions(d,e,kind,old,new,old_raw,new_raw,roster,sbl_raw=None):
    require(kind in PAIRS and d<e,"TRANSITION_SCOPE")
    a,b=index(old),index(new)
    require(set(a)<=set(old_raw) and set(b)<=set(new_raw),"ENDPOINT_SOURCE")
    for seq,day in ((old,d),(new,e)):
        require(all(r["market"]=="twse" and r["report_date"]==day and roster.get(r["stock_id"])=="twse"
                    for r in seq),"ENDPOINT_IDENTITY")
    issues=[]
    totals={}
    for cur,prev in PAIRS[kind]:
        counts=Counter()
        for sid,m in sorted(roster.items()):
            if m!="twse":
                continue
            x=endpoint(a.get(sid),old_raw.get(sid),cur)
            y=endpoint(b.get(sid),new_raw.get(sid),prev)
            u,v=x["value"],y["value"]
            status="MISSING_ENDPOINT" if u is None or v is None else "MATCH" if u==v else "DIFFERENT"
            counts[status]+=1
            if status=="MATCH":
                continue
            item={"market":"twse","stock_id":sid,"from":d,"to":e,"kind":kind,"field":cur,
                  "status":status,"old_current":x,"new_previous":y,
                  "delta_new_previous_minus_old_current":v-u if status=="DIFFERENT" else None,
                  "cause":"UNRESOLVED","cause_verified":False}
            if cur=="current_short" and sbl_raw is not None:
                item["same_date_short_crosscheck"]={
                    "old_current":short_cross(u,sbl_raw[0].get(sid),6),
                    "new_previous":short_cross(v,sbl_raw[1].get(sid),2)}
            issues.append(item)
        require(sum(counts.values())==sum(m=="twse" for m in roster.values()),"TRANSITION_CONSERVATION")
        totals[cur]=dict(counts)
    return issues,totals

def summarize_issues(issues):
    # Conservative mask for the affected source family at BOTH endpoints.
    # The old immutable candidate archive remains unchanged.
    masks={}
    for r in issues:
        for d in (r["from"],r["to"]):
            k=(r["market"],r["stock_id"],d,r["kind"])
            masks.setdefault(k,set()).add(r["status"]+":"+r["field"])
    rows=[{"market":m,"stock_id":s,"report_date":d,"kind":k,"reasons":sorted(reasons)}
          for (m,s,d,k),reasons in sorted(masks.items())]
    summary={"issue_count":len(issues),
             "different_fields":sum(r["status"]=="DIFFERENT" for r in issues),
             "missing_endpoint_fields":sum(r["status"]=="MISSING_ENDPOINT" for r in issues),
             "distinct_differing_stocks":len({r["stock_id"] for r in issues if r["status"]=="DIFFERENT"}),
             "distinct_affected_stocks":len({r["stock_id"] for r in issues}),
             "quarantine_source_stock_days":len(rows),
             "quarantine_by_kind":dict(Counter(r["kind"] for r in rows)),
             "delta_sign_counts":dict(Counter("POSITIVE" if r["delta_new_previous_minus_old_current"]>0 else "NEGATIVE"
                                             for r in issues if r["status"]=="DIFFERENT")),
             "missing_endpoint_state_pairs":dict(Counter(r["old_current"]["state"]+"/"+r["new_previous"]["state"]
                                             for r in issues if r["status"]=="MISSING_ENDPOINT"))}
    return rows,summary

def verify_parent(root,secret):
    p=root/PARENT
    meta=file_meta(root,p,MAX_STATE+100)
    require(meta["sha256"]==PIN and meta["bytes"]==SIZE,"V84_PIN")
    raw=safe_read(p,MAX_STATE+100)
    require(len(raw)==SIZE and hashlib.sha256(raw).hexdigest()==PIN,"V84_RAW_PIN")
    obj=open_state(raw,hmac.digest(secret,b"V84 TWSE credit SBL pilot v1","sha256"))
    r=obj["report"]
    require(obj["schema"]=="V84_TWSE_HISTORY_PILOT_V1" and obj["research_only"] is True
            and r["status"]=="V84_TWSE_CREDIT_SBL_HISTORY_PILOT_COMPLETE"
            and r["dates"]==list(v84.DATES) and r["roster_rows"]==901 and r["source_roster_date"]=="2026-12-01"
            and r["complete_source_pairs"]==5 and r["http_request_attempts"]==10 and r["first_failure"] is None
            and all(r[k] is False for k in FLAGS) and r["model_release"]=="BLOCKED"
            and all(r[k]==0 for k in ("approved_training_rows","approved_total_return_rows","model_fit_runs",
                 "actual_predictions_issued","production_neon_writes","line_messages_sent")),"V84_SCOPE")
    folder=root/(p.stem+"-sources")
    require(read_json(folder/"report.json")=={**r,"archive":meta},"V84_REPORT_PARITY")
    return obj,folder

def run(root,supplement,secret,out):
    cal=load_frozen_calendar(root,supplement)
    require(tuple(cal[-5:])==v84.DATES,"CALENDAR")
    roster=roster_from_archive(root,secret)
    require(len(roster)==1429 and sum(m=="twse" for m in roster.values())==901,"ROSTER")
    obj,folder=verify_parent(root,secret)
    report=obj["report"]
    batches=obj["batches"]
    receipts=report["source_receipts"]
    expected=[(d,k) for d in v84.DATES for k in v84.KINDS]
    require([(r["date"],r["kind"]) for r in receipts]==expected
            and [(b["date"],b["kind"]) for b in batches]==expected,"BATCH_ORDER")
    parsed={}
    raws={}
    for receipt,batch in zip(receipts,batches,strict=True):
        key=receipt["date"],receipt["kind"]
        parsed[key],raws[key]=replay_batch(folder,receipt,batch,roster)
    issues=[]
    links=[]
    totals={k:Counter() for k in EXPECTED}
    for i,(d,e) in enumerate(zip(v84.DATES,v84.DATES[1:])):
        for k in v84.KINDS:
            records,c=transitions(d,e,k,parsed[d,k],parsed[e,k],raws[d,k],raws[e,k],roster,
                                   (raws[d,"sbl"],raws[e,"sbl"]))
            require(c==v84.continuity(parsed[d,k],parsed[e,k],k,roster),"CONTINUITY_PARITY")
            if k=="credit":
                require(tuple(c[f].get("DIFFERENT",0) for f in ("current_margin","current_short"))
                        ==EXPECTED_DIFF[i],"DIFFERENCE_PARITY")
            issues.extend(records)
            links.append({"from":d,"to":e,"kind":k,"counts":c})
            for f,count in c.items():
                totals[f].update(count)
    require(links==report["adjacent_reference_session_checks"]
            and {f:dict(c) for f,c in totals.items()}==EXPECTED,"V84_TRANSITION_PARITY")
    cross={d:v84.crosscheck(parsed[d,"credit"],parsed[d,"sbl"]) for d in v84.DATES}
    require(cross==report["credit_sbl_same_date_comparison"],"V84_CROSS_PARITY")
    masks,summary=summarize_issues(issues)
    require(summary["different_fields"]==38 and summary["missing_endpoint_fields"]==44,"ISSUE_COUNTS")
    impact=Counter()
    for mask in masks:
        row=index(parsed[mask["report_date"],mask["kind"]]).get(mask["stock_id"])
        if row:
            names=v84.credit.FACTORS if mask["kind"]=="credit" else v84.sbl.FACTORS
            for f,value in zip(names,row["values"],strict=True):
                if value is not None:
                    impact[f]+=1
    result={"status":"V85_CREDIT_CONTINUITY_DIAGNOSTICS_COMPLETE","v84_archive_sha256":PIN,
            "source_receipts_replayed":10,"source_batches_replayed":10,"transition_field_checks":10812,
            "transition_counts":EXPECTED,"adjacent_reference_session_checks":links,**summary,
            "masked_numeric_candidates_by_factor":dict(impact),"source_family_mask_both_endpoints":True,
            "cause_verified_count":0,"raw_sources_modified":False,"parent_archive_modified":False,
            "no_balance_repair_or_imputation":True,"stock_level_evidence_encrypted_only":True,
            "quarantine_mask_is_research_diagnostic_not_global_release_policy":True,
            **{k:False for k in FLAGS},"approved_training_rows":0,"approved_total_return_rows":0,
            "actual_predictions_issued":0,"model_fit_runs":0,"model_release":"BLOCKED",
            "http_requests":0,"production_neon_writes":0,"line_messages_sent":0}
    payload={"schema":"V85_CREDIT_CONTINUITY_DIAGNOSTICS_V1","sealed_at_utc":datetime.now(timezone.utc).isoformat(),
             "research_only":True,"report":result,"issues":issues,"quarantine":masks}
    key=hmac.digest(secret,b"V85 credit continuity diagnostics v1","sha256")
    sha=seal(out,key,payload)
    meta=file_meta(root,out,MAX_STATE+100)
    require(meta["sha256"]==sha and open_state(safe_read(out,MAX_STATE+100),key)==payload,"ARCHIVE_READBACK")
    return {**result,"archive":meta}

def main():
    p=argparse.ArgumentParser(description=__doc__)
    for n in ("root","calendar-supplement","vault","output"):
        p.add_argument("--"+n,type=Path,required=True)
    a=p.parse_args()
    root,out=a.root.absolute(),a.output.absolute()
    require(out.parent==root and out.suffix==".v51seed" and not out.exists() and not out.is_symlink()
            and not out.with_suffix(".json").exists() and not out.with_suffix(".json").is_symlink()
            and not any(_is_reparse(x) or not x.is_dir() or (x/".git").exists() for x in (root,*root.parents)),"PRIVATE_OUTPUT")
    from scripts.twse_archive_key_vault import load_archive_key_hex
    secret=secret_from_key(load_archive_key_hex(a.vault))
    try:
        result=run(root,a.calendar_supplement.absolute(),secret,out)
    finally:
        del secret
    v84.write_json(out.with_suffix(".json"),result)
    print(json.dumps(result,ensure_ascii=False,indent=2,allow_nan=False))

if __name__=="__main__":
    main()
