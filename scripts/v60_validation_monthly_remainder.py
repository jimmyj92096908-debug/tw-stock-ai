"""Complete the remaining bounded TWSE issuer/month evidence capture."""
import argparse
from collections import Counter
from datetime import datetime,timezone
import hashlib
import json
from pathlib import Path
import time
from scripts.v51_continuation_seed import read_bounded
from scripts.v51_issuer_3416_cash_capture import write_json
from scripts.v51_issuer_depth import load_frozen_calendar
from scripts.v51_monthly_gap_review import review
from scripts.v60_validation_gap_plan import collect
from scripts.v60_validation_monthly_pilot import PARENT_SHA,URL,MAX_BYTES,targets,inspect,fetch
from scripts.v60_action_gap_replay import run as replay,read

FOLDER="v60-validation-twse-monthly-pilot-02"
PINS={
"twse-2371-2025-06":"e9560f64179f6389876c02f5c9c90f95e599779f65a0d962fa9d81fde1fc0554",
"twse-2101-2025-09":"371c53bf2230ca993feebe8668d0df3f64027e11b4562251ecb7b1ce7847262e",
"twse-2832-2025-10":"02fe2c8f03b66029e0c42f9f6108e1411187ca8a55aee0a977908492b9e25703",
"twse-6120-2025-09":"0ca09e6f68f4dae3c802428466cea4fc1d776e35e0a8edb9af6516748472f591",
"twse-2025-2025-02":"a8b0a0edd73529ca8ea18f84950d3bd9abf9f25222becbc8e77a2f5d62283e88",
"twse-2327-2025-08":"8c671d70d1a3ac0d8279f09685ba5f5bcff70aba2a167a27421818cf65da24e7",
"twse-4414-2025-07":"afcfbf89d309b0f1399a9255a58ecbf35ef969a142540820ea2e92692f80c611",
"twse-9927-2025-11":"a99fdf9164dc2f108149a7eef20dce6c2378f88e34e8baabbb46ac8f44db068c"}
LIMIT=24
def stem(j):
    return f'twse-{j["stock_id"]}-{j["month"]}'

def select(jobs,cache,prior):
    if len({stem(j) for j in jobs})!=len(jobs) or set(cache)!={(j["stock_id"],j["month"]) for j in jobs}:
        raise ValueError("MONTH2_SCOPE")
    if not set(prior)<={stem(j) for j in jobs}:
        raise ValueError("MONTH2_PRIOR_SCOPE")
    selected=[];cached=[]
    for j in jobs:
        outcomes,n=cache[j["stock_id"],j["month"]]
        if set(outcomes)!=set(j["dates"]) or type(n) is not int or n<0:
            raise ValueError("MONTH2_CACHE")
        if stem(j) in prior:
            continue
        if n:
            cached.append({**j,"cache_outcomes":outcomes,"matched_payloads":n})
        elif set(outcomes.values())=={"no_matched_month"}:
            selected.append(j)
        else:
            raise ValueError("MONTH2_CACHE_STATUS")
    if len(selected)>LIMIT:
        raise ValueError("MONTH2_LIMIT")
    return selected,cached

def capture(dest,jobs,*,fetcher=fetch,pause=time.sleep):
    if not 1<=len(jobs)<=LIMIT or len({stem(j) for j in jobs})!=len(jobs):
        raise ValueError("MONTH2_BATCH")
    evidence=[];counts=Counter();calls=0
    for j in jobs:
        if calls:
            pause(4)
        calls+=1
        s,m=j["stock_id"],j["month"]
        try:
            body=fetcher(s,m)
            if not isinstance(body,bytes) or not 0<len(body)<=MAX_BYTES:
                raise ValueError("MONTH2_BODY")
            rec={"source_url":URL,"stock_id":s,"month":m,"params":{"response":"json","date":m.replace("-","")+"01","stockNo":s},
                 "raw_sha256":hashlib.sha256(body).hexdigest(),"size":len(body),
                 "captured_at_utc":datetime.now(timezone.utc).isoformat(),"parent_report_sha256":PARENT_SHA}
            path=dest/(stem(j)+".response.json")
            with path.open("xb") as f:
                f.write(body)
            write_json(dest/(stem(j)+".receipt.json"),rec)
            if read_bounded(path,MAX_BYTES)!=body:
                raise ValueError("MONTH2_READBACK")
            outcomes=inspect(body,j)
            evidence.append({**j,"receipt":rec,"outcomes":outcomes})
            counts.update(v["status"] for v in outcomes.values())
            if any(v["status"]=="UNVERIFIED_NO_DATA_OR_ERROR" for v in outcomes.values()):
                break
        except (ValueError,TypeError,ArithmeticError,OSError) as e:
            evidence.append({**j,"status":"BLOCKED","error_type":type(e).__name__})
            counts["BLOCKED"]+=len(j["dates"])
            break
        print(f"V60 MONTHLY REMAINDER {calls}/{len(jobs)} {s} {m}",flush=True)
    if len(evidence)!=calls or sum(counts.values())!=sum(len(j["dates"]) for j in jobs[:calls]):
        raise ValueError("MONTH2_CONSERVATION")
    complete=calls==len(jobs) and not counts["BLOCKED"] and not counts["UNVERIFIED_NO_DATA_OR_ERROR"]
    return {"status":"V60_TWSE_MONTHLY_REMAINDER_COMPLETE" if complete else "V60_TWSE_MONTHLY_REMAINDER_PARTIAL",
            "http_request_attempts":calls,"outcome_counts":dict(counts),"evidence":evidence,
            "unattempted_jobs":len(jobs)-calls,"unattempted_gap_keys":sum(len(j["dates"]) for j in jobs[calls:])}

def run(root,calendar,*,retrieve=False):
    parent=replay(root,calendar)
    if parent["monthly_response_sha256"]!=PINS or parent["matched_gap_keys"]!=51:
        raise ValueError("MONTH2_PRIOR_PIN")
    raw=read(root,root/"v60-validation-label-audit-20261202.json",2*1024*1024)
    if hashlib.sha256(raw).hexdigest()!=PARENT_SHA:
        raise ValueError("MONTH2_PARENT")
    groups,refs,edges=collect(json.loads(raw),calendar)
    jobs=targets(groups,refs,edges)
    cache={}
    summary=review(groups,root,on_target=lambda s,m,o,n:cache.__setitem__((s,m),(o,n)))
    selected,cached=select(jobs,cache,PINS)
    if (len(jobs),sum(len(j["dates"]) for j in jobs),len(selected),sum(len(j["dates"]) for j in selected),
        len(cached),sum(len(j["dates"]) for j in cached))!=(33,93,24,41,1,1):
        raise ValueError("MONTH2_PLAN_DRIFT")
    r={"status":"V60_TWSE_MONTHLY_REMAINDER_PLAN_COMPLETE","parent_report_sha256":PARENT_SHA,
        "prior_replayed_responses":8,"prior_gap_keys":51,"selected_jobs":selected,
        "selected_job_count":len(selected),"selected_gap_keys":41,"cached_jobs":cached,
        "monthly_cache_review":summary,"tpex_gap_keys_pending":44,"http_request_attempts":0,
        "approved_new_rows":0,"approved_training_rows":0,"source_absence_proves_suspension":False,
        "actual_fill_verified":False,"production_neon_writes":0,"line_messages_sent":0,
        "model_release":"BLOCKED","trade_authorized":False}
    if retrieve:
        dest=root/FOLDER
        dest.mkdir(exist_ok=False)
        write_json(dest/"plan.json",r)
        r.update(capture(dest,selected))
        write_json(dest/"report.json",r)
    return r

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--root",type=Path,required=True)
    p.add_argument("--calendar-supplement",type=Path,required=True)
    p.add_argument("--retrieve",action="store_true")
    a=p.parse_args()
    cal=load_frozen_calendar(a.root,a.calendar_supplement)
    if cal[-1]!="2026-11-27":
        raise ValueError("MONTH2_CALENDAR")
    r=run(a.root,cal,retrieve=a.retrieve)
    print(json.dumps({k:v for k,v in r.items() if k!="evidence"},indent=2,allow_nan=False))
    if r["status"].endswith("_PARTIAL"):
        raise SystemExit(2)

if __name__=="__main__":
    main()
