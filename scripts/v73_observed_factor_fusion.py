"""Read-only source replay and encrypted observed-time candidate fusion.
Uses the Dec 1 roster, not the Dec 2 tradable universe. Never backdates a feature.
"""
import argparse
from collections import Counter
from datetime import date,datetime,timezone
from decimal import Decimal,InvalidOperation
import hashlib
import hmac
import json
from pathlib import Path
import re
from scripts import v51_tdcc_probe as td
from scripts import v51_fusion_candidate_archive as ff
from scripts import v60_tdcc_adjustment_audit as ta
from scripts.v51_dashboard_fundamentals import cutoff,TW
from scripts.v51_dashboard_valuation import PINS
from scripts.v51_daily_bundle import file_meta
from scripts.v51_next_lagged_chip import open_state,seal,MAX_STATE
from scripts.v51_continuation_seed import _is_reparse,read_bounded
from scripts.v51_mops_daily_score import digest

FIELDS=ff.FIELDS+("tdcc_big_pct","tdcc_mega_pct","tdcc_small_pct")
KINDS=("revenue","income","balance","balance","valuation","valuation","valuation")
CUTS=("2026-12-01","2026-12-02")
EXCLUDED={"1589","1808"}

def require(ok,why):
    if not ok:
        raise ValueError(why)

def timestamp(s):
    t=datetime.fromisoformat(s)
    require(t.utcoffset() is not None,"TIMEZONE")
    return t.astimezone(timezone.utc)

def number(v):
    if v is None:
        return None
    require(isinstance(v,str) and len(v)<=100,"NUMERIC_TYPE")
    try:
        x=Decimal(v)
    except InvalidOperation as e:
        raise ValueError("NUMERIC_VALUE") from e
    require(x.is_finite() and abs(x)<=Decimal("1e30"),"NUMERIC_VALUE")
    return x

def observation(field,value,observed,archive,at,quality="CANDIDATE"):
    number(value)
    require(at.utcoffset() is not None and archive.utcoffset() is not None,"TIMEZONE")
    if value is None:
        return {"value":None,"status":"MISSING_NUMERIC","available_not_before_utc":None}
    require(observed is not None and observed.utcoffset() is not None,"MISSING_SOURCE_TIME")
    available=max(observed,archive)
    stamp=available.astimezone(timezone.utc).isoformat()
    if available>at:
        return {"value":None,"status":"NOT_YET_LOCALLY_AVAILABLE","available_not_before_utc":stamp}
    return {"value":value,"status":quality,"available_not_before_utc":stamp}

def finance_row(row,archive,at):
    m,s=row["market"],row["stock_id"]
    require(m in PINS and re.fullmatch(r"[1-9][0-9]{3}",s) and s not in EXCLUDED
            and len(row["values"])==len(ff.FIELDS),"IDENTITY")
    sources=row["source_times"]
    require(set(sources)<=set(KINDS),"SOURCE_SCHEMA")
    observed={}
    for k,p in sources.items():
        if k=="valuation":
            require(p=={"report_date":"2026-12-01","captured_at_utc":PINS[m][2],
                        "raw_sha256":PINS[m][0],"close_crosschecked":m=="twse"},"VALUATION_PIN")
            t=timestamp(p["captured_at_utc"])
            require(t>cutoff("2026-12-01"),"VALUATION_CLOCK")
        else:
            require(set(p)=={"period","first_seen"},"FINANCIAL_SOURCE")
            t=timestamp(p["first_seen"])
            require(date.fromisoformat(p["period"])<=t.astimezone(TW).date()
                    and t<=cutoff("2026-12-01"),"FINANCIAL_CLOCK")
        require(t<=archive,"ARCHIVE_CLOCK")
        observed[k]=t
    out={}
    for f,v,k in zip(ff.FIELDS,row["values"],KINDS,strict=True):
        n=number(v)
        if n is not None and f in ("pe","pb"):
            require(n>0,"POSITIVE_VALUATION")
        if n is not None and f in ("yield_pct","debt_to_assets_pct","current_ratio"):
            require(n>=0,"NONNEGATIVE_RATIO")
        q="CANDIDATE_PRICE_CROSSCHECK_UNAVAILABLE" if k=="valuation" and m=="tpex" else "CANDIDATE"
        out[f]=observation(f,v,observed.get(k),archive,at,q)
    return out

def combine(rows,td_rows,archive,td_seen,at):
    result=[]
    counts=Counter()
    roster={(r["market"],r["stock_id"]) for r in rows}
    require(len(roster)==len(rows) and set(td_rows)<=roster,"ROSTER_SCOPE")
    for row in rows:
        m,s=row["market"],row["stock_id"]
        values=finance_row(row,archive,at)
        t=td_rows.get((m,s))
        for f,k in zip(FIELDS[7:],("big_pct","mega_pct","small_pct"),strict=True):
            if t is None:
                values[f]={"value":None,"status":"TDCC_SOURCE_QUARANTINED_OR_MISSING","available_not_before_utc":None}
            else:
                v=number(t[k])
                require(v is not None and 0<=v<=100 and t["as_of_date"]=="2026-11-27","TDCC_VALUE")
                values[f]=observation(f,t[k],td_seen,archive,at)
        for f,v in values.items():
            counts[f,v["status"]]+=1
        counts["all_numeric",all(v["value"] is not None for v in values.values())]+=1
        counts["all_standard_candidate",all(v["status"]=="CANDIDATE" for v in values.values())]+=1
        result.append({"market":m,"stock_id":s,"factors":values})
    return result,{"roster_rows":len(rows),"all_ten_numeric":counts["all_numeric",True],
                   "all_ten_standard_candidates":counts["all_standard_candidate",True],
                   "by_factor":{f:{status:n for (field,status),n in counts.items() if field==f} for f in FIELDS}}

def load(root,secret):
    p=root/ff.NAME
    meta=file_meta(root,p,MAX_STATE+100)
    raw=read_bounded(p,MAX_STATE+100)
    require(meta["sha256"]==td.PIN==hashlib.sha256(raw).hexdigest(),"FUSION_PIN")
    obj=open_state(raw,ff.key(secret))
    require(obj["schema"]=="V51_FINANCIAL_FUSION_CANDIDATES_V1"
            and obj["source_signal_date"]=="2026-12-01" and obj["fields"]==list(ff.FIELDS)
            and obj["rows_sha256"]==td.ROWS_PIN==digest(obj["rows"])
            and obj["approved_training_rows"]==0 and obj["model_release"]=="BLOCKED"
            and obj["trade_authorized"] is False and obj["historical_backfill_approved"] is False,"FUSION_BINDING")
    archive=timestamp(obj["local_sealed_at_utc"])
    require(archive>=ff.FLOOR,"FUSION_STAMP")
    roster=td.roster_from_archive(root,secret)
    folder=root/"v51-tdcc-probe-first"
    paths=[folder/n for n in ("source.csv","receipt.json","report.json")]
    require(not any(_is_reparse(p) or not p.is_file() for p in paths)
            and not _is_reparse(folder),"TDCC_PATH")
    body=read_bounded(paths[0],td.MAX)
    receipt=json.loads(read_bounded(paths[1],16384))
    prior=json.loads(read_bounded(paths[2],65536))
    ta.replay(body,receipt,prior,roster)
    seen=timestamp(receipt["captured_at_utc"])
    parsed=td.parse(body,roster,seen)
    rows=parsed["rows"]
    require(len(rows)==1383 and td.digest(rows)==ta.CANDIDATE_SHA,"TDCC_PIN")
    require(len(obj["rows"])==1429 and file_meta(root,p,MAX_STATE+100)==meta,"FUSION_DRIFT")
    return obj,archive,{(r["market"],r["stock_id"]):r for r in rows},seen

def output_key(secret):
    return hmac.digest(secret,b"V73 observed candidate fusion v1","sha256")

def run(root,secret,out,now):
    obj,archive,td_rows,td_seen=load(root,secret)
    require(now.utcoffset() is not None and now>=max(archive,td_seen,cutoff(CUTS[-1])),"RUN_CLOCK")
    reports=[]
    for d in CUTS:
        rows,stats=combine(obj["rows"],td_rows,archive,td_seen,cutoff(d))
        reports.append({"cutoff":cutoff(d).isoformat(),**stats})
    require(reports[0]["all_ten_numeric"]==0 and all(
        all(r["by_factor"][f].get("CANDIDATE",0)==0 and
            r["by_factor"][f].get("CANDIDATE_PRICE_CROSSCHECK_UNAVAILABLE",0)==0 for f in FIELDS)
        for r in reports[:1]),"NO_BACKDATE")
    payload={"schema":"V73_OBSERVED_FACTOR_CANDIDATES_V1",
             "sealed_at_utc":now.astimezone(timezone.utc).isoformat(),
             "cutoff_replay":cutoff(CUTS[-1]).isoformat(),"source_roster_date":"2026-12-01",
             "source_fusion_sha256":td.PIN,"source_tdcc_sha256":ta.RAW_SHA,
             "fields":list(FIELDS),"rows":rows,"rows_sha256":digest(rows),
             "research_only":True,"independent_time_verified":False,
             "target_session_roster_verified":False,"approved_training_rows":0,
             "model_release":"BLOCKED","trade_authorized":False}
    sha=seal(out,output_key(secret),payload)
    meta=file_meta(root,out,MAX_STATE+100)
    require(meta["sha256"]==sha and open_state(read_bounded(out,MAX_STATE+100),output_key(secret))==payload,
            "OUTPUT_READBACK")
    return {"status":"V73_OBSERVED_FACTOR_FUSION_COMPLETE","archive":meta,
            "rows_sha256":payload["rows_sha256"],"source_roster_date":"2026-12-01",
            "source_archive_local_sealed_at":archive.isoformat(),"tdcc_first_observed_utc":td_seen.isoformat(),
            "cutoffs":reports,"target_session_roster_verified":False,
            "independent_time_verified":False,"historical_backfill_approved":False,
            "tdcc_weekly_change_available":False,"financial_candidates_not_model_features":True,
            "model_fit_runs":0,"approved_training_rows":0,"approved_total_return_rows":0,
            "model_release":"BLOCKED","trade_authorized":False,
            "http_requests":0,"production_neon_writes":0,"line_messages_sent":0}

def main():
    p=argparse.ArgumentParser(description=__doc__)
    for n in ("root","vault","output"):
        p.add_argument("--"+n,type=Path,required=True)
    a=p.parse_args()
    root,out=a.root.absolute(),a.output.absolute()
    require(out.parent==root and out.suffix==".v51seed"
            and not any(_is_reparse(x) or not x.is_dir() or (x/".git").exists()
                        for x in (root,*root.parents)),"PRIVATE_OUTPUT_PATH")
    from scripts.twse_archive_key_vault import load_archive_key_hex
    secret=td.secret_from_key(load_archive_key_hex(a.vault))
    try:
        result=run(root,secret,out,datetime.now(timezone.utc))
    finally:
        del secret
    print(json.dumps(result,indent=2,allow_nan=False))

if __name__=="__main__":
    main()
