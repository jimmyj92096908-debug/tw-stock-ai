"""Bounded TWSE monthly outcome evidence pilot, no price or label repairs."""
import argparse
from collections import Counter,defaultdict
from datetime import datetime,timezone
import hashlib
import json
from pathlib import Path
import time
from scripts.v51_continuation_seed import _is_reparse,read_bounded
from scripts.v51_issuer_3416_cash_capture import write_json
from scripts.v51_issuer_depth import load_frozen_calendar
from scripts.v51_monthly_gap_review import review,parse_monthly
from scripts.v51_gap_monthly_pilot import fetch,URL,MAX_BYTES
from scripts.v60_validation_gap_plan import collect

PARENT_SHA="0a2cc3599437464e865fe83576ffa6ab751222220d3efa24a4084d55b2abf40a"
BATCH=8
FOLDER="v60-validation-twse-monthly-pilot-01"

def targets(groups,refs,edges):
    out=defaultdict(set)
    for (market,d),codes in groups.items():
        if market=="twse":
            for s in codes:
                out[s,d[:7]].add(d)
    result=[]
    for (s,m),days in out.items():
        result.append({"stock_id":s,"month":m,"dates":sorted(days),
            "edge_keys":sum(("twse",s,d) in edges for d in days),
            "affected_labels":len(set().union(*(refs["twse",s,d] for d in days)))})
    return sorted(result,key=lambda r:(-r["edge_keys"],-len(r["dates"]),-r["affected_labels"],r["stock_id"],r["month"]))

def choose(jobs,cache):
    if set(cache)!={(r["stock_id"],r["month"]) for r in jobs}:
        raise ValueError("MONTH_CACHE_TARGET_PARITY")
    pending=[]
    for r in jobs:
        outcomes,n=cache[r["stock_id"],r["month"]]
        if set(outcomes)!=set(r["dates"]) or n<0:
            raise ValueError("MONTH_CACHE_DATE_PARITY")
        if n==0:
            if set(outcomes.values())!={"no_matched_month"}:
                raise ValueError("MONTH_CACHE_OUTCOME_PARITY")
            pending.append(r)
    return pending[:BATCH]

def inspect(raw,job):
    if not isinstance(raw,bytes) or not 0<len(raw)<=MAX_BYTES:
        raise ValueError("MONTH_BODY_LIMIT")
    obj=json.loads(raw.decode("utf-8-sig"))
    if not isinstance(obj,dict) or obj.get("stat")!="OK":
        return {d:{"status":"UNVERIFIED_NO_DATA_OR_ERROR"} for d in job["dates"]}
    s,m,rows=parse_monthly(obj)
    if (s,m)!=(job["stock_id"],job["month"]):
        raise ValueError("MONTH_IDENTITY")
    out={}
    for d in job["dates"]:
        v=rows.get(d)
        if d not in rows:
            out[d]={"status":"NO_ROW"}
        elif v is None or v[-1]<=0:
            out[d]={"status":"UNPRICED_OR_ZERO_VOLUME"}
        else:
            out[d]={"status":"POSITIVE_VOLUME_PRICE_CANDIDATE","scaled_ohlcv":list(v)}
    return out

def run(root,calendar,*,retrieve=False,fetcher=fetch,pause=time.sleep):
    source=root/"v60-validation-label-audit-20261202.json"
    if any(_is_reparse(p) or not p.is_dir() for p in (root,*root.parents)) or _is_reparse(source) or not source.is_file():
        raise ValueError("MONTH_ROOT")
    raw=read_bounded(source,2*1024*1024)
    if hashlib.sha256(raw).hexdigest()!=PARENT_SHA:
        raise ValueError("MONTH_PARENT_PIN")
    groups,refs,edges=collect(json.loads(raw),calendar)
    if (len(refs),len(groups),len(edges))!=(137,118,34):
        raise ValueError("MONTH_PARENT_COUNTS")
    jobs=targets(groups,refs,edges)
    cache={}
    summary=review(groups,root,on_target=lambda s,m,o,n:cache.__setitem__((s,m),(o,n)))
    selected=choose(jobs,cache)
    result={"status":"V60_TWSE_MONTHLY_PILOT_PLAN_COMPLETE","parent_report_sha256":PARENT_SHA,
        "monthly_cache_review":summary,"issuer_month_jobs":len(jobs),
        "selected_jobs":selected,"selected_job_count":len(selected),"batch_limit":BATCH,
        "selected_gap_keys":sum(len(r["dates"]) for r in selected),
        "http_request_attempts":0,"approved_new_rows":0,"approved_training_rows":0,
        "source_absence_proves_suspension":False,"actual_fill_verified":False,
        "production_neon_writes":0,"line_messages_sent":0,"model_release":"BLOCKED","trade_authorized":False}
    if not retrieve or not selected:
        return result
    dest=root/FOLDER
    dest.mkdir(exist_ok=False)
    write_json(dest/"plan.json",result)
    evidence=[];counts=Counter()
    for j in selected:
        if evidence:
            pause(4)
        result["http_request_attempts"]+=1
        stem=f'twse-{j["stock_id"]}-{j["month"]}'
        try:
            body=fetcher(j["stock_id"],j["month"])
            if not isinstance(body,bytes) or not 0<len(body)<=MAX_BYTES:
                raise ValueError("MONTH_BODY_LIMIT")
            receipt={"source_url":URL,"stock_id":j["stock_id"],"month":j["month"],
                "params":{"response":"json","date":j["month"].replace("-","")+"01","stockNo":j["stock_id"]},
                "raw_sha256":hashlib.sha256(body).hexdigest(),"size":len(body),
                "captured_at_utc":datetime.now(timezone.utc).isoformat(),"parent_report_sha256":PARENT_SHA}
            path=dest/(stem+".response.json")
            with path.open("xb") as f:
                f.write(body)
            write_json(dest/(stem+".receipt.json"),receipt)
            if read_bounded(path,MAX_BYTES)!=body:
                raise ValueError("MONTH_READBACK")
            outcomes=inspect(body,j)
            counts.update(v["status"] for v in outcomes.values())
            evidence.append({**j,"receipt":receipt,"outcomes":outcomes})
        except (ValueError,TypeError,ArithmeticError,OSError) as e:
            evidence.append({**j,"status":"BLOCKED","error_type":type(e).__name__})
            counts["BLOCKED"]+=len(j["dates"])
            break
        print(f'V60 MONTHLY {len(evidence)}/{len(selected)}',flush=True)
    if sum(counts.values())!=sum(len(j["dates"]) for j in evidence):
        raise ValueError("MONTH_PILOT_CONSERVATION")
    result.update(status="V60_TWSE_MONTHLY_PILOT_COMPLETE" if len(evidence)==len(selected) and not counts["BLOCKED"] else "V60_TWSE_MONTHLY_PILOT_PARTIAL",
        outcome_counts=dict(counts),evidence=evidence)
    write_json(dest/"report.json",result)
    return result

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--root",type=Path,required=True)
    p.add_argument("--calendar-supplement",type=Path,required=True)
    p.add_argument("--retrieve",action="store_true")
    a=p.parse_args()
    cal=load_frozen_calendar(a.root,a.calendar_supplement)
    if cal[-1]!="2026-11-27":
        raise ValueError("MONTH_CALENDAR")
    r=run(a.root,cal,retrieve=a.retrieve)
    print(json.dumps({k:v for k,v in r.items() if k!="evidence"},indent=2,allow_nan=False))

if __name__=="__main__":
    main()
