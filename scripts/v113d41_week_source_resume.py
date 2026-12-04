"""V113D4.1: pinned partial-week resume, preserving all old receipts.

Revalidate 14 admitted receipts. Diagnose only two reviewed jobs, allow a
known legacy receipt shape only after strict byte and semantic checks.
Fresh TWSE flow must corroborate the prior valid candidate's row digest.
At most 31 requests; no retries, old writes or model admission.
"""
import argparse
from collections import Counter
from datetime import datetime,timezone,date,timedelta
import hashlib
import json
from pathlib import Path
import shutil
import time
from scripts import v113d4_week_source_reuse as w
from scripts.v51_institutional_daily_windows import Windows

require=w.require
PRIOR_SHA="893e54b337cd970e27018e5308f23a0a7dd9e7e9770cd5c3365ab5ba997e4d1c"
FULL=("2026-11-30","tpex","full")
FLOW=("2026-12-01","twse","institutional")
FLOW_PIN="c6882d2ad47b4c02cfa8c819c14b96e47c9d6f2f5870bfdaeacabf2bf8f6d31f"
REVIEW={FULL:([],1),FLOW:([FLOW_PIN],2)}
GOOD={"ARITHMETIC_CANDIDATE","PARSED_DATED_QUOTE","PARSED_OBSERVED_EVENTS","EXACT_NO_MATCH_NOT_COVERAGE"}
FIELDS={"source","params","raw_sha256","size","captured_at_utc"}

def key_of(r):
    return r["date"],r["market"],r["kind"]

def prior_rows(r):
    require(r["status"]=="V113D4_WEEK_SOURCE_REVIEW" and r["parent_sha256"]==w.PARENT_SHA
        and r["candidate_dates"]==list(w.DATES) and r["planned_source_jobs"]==45
        and r["verified_source_candidates"]==r["reused_local_receipts"]==14
        and r["http_request_attempts"]==r["automatic_retries"]==0
        and r["feature_recomputation_executed"] is False and r["model_release"]=="BLOCKED"
        and r["trade_authorized"] is False and r["actual_predictions_issued"]==0,"PRIOR_SCOPE")
    rows=r["entries"];require([key_of(x) for x in rows]==list(w.jobs()),"PRIOR_ORDER")
    by={key_of(x):x for x in rows}
    require(sum(x["status"] in GOOD for x in rows)==14
        and sum(x["status"]=="MISSING_OR_NOT_REQUESTED" for x in rows)==29
        and {key_of(x) for x in rows if x["status"]=="SOURCE_REVIEW"}==set(REVIEW),"PRIOR_COUNTS")
    for k,(hashes,n) in REVIEW.items():
        require(by[k]["candidate_hashes"]==hashes and by[k]["invalid_receipts"]==n,"PRIOR_REVIEW")
    return by

def normalized_receipt(rec,key):
    require(isinstance(rec,dict),"RECEIPT_OBJECT")
    extra=set(rec)-FIELDS
    require(FIELDS<=set(rec) and extra<= {"date","http_status"},"RECEIPT_SCHEMA")
    if "date" in extra:require(rec["date"]==key[0],"LEGACY_DATE")
    if "http_status" in extra:require(type(rec["http_status"]) is int and rec["http_status"]==200,"LEGACY_HTTP_STATUS")
    return {k:rec[k] for k in FIELDS}

def old_reviews(root,*,inspector=w.inspect):
    plan=w.jobs();rev={w.signature(*plan[k]):k for k in REVIEW}
    found={k:{} for k in REVIEW};errors={k:Counter() for k in REVIEW}
    legacy=Counter();scanned=0
    for folder in sorted(root.iterdir()):
        if not folder.name.startswith("v51-") or not folder.is_dir() or w.d.v.p._is_reparse(folder) or (folder/".git").exists():continue
        for path in sorted(folder.glob("*.receipt.json")):
            scanned+=1;require(scanned<=30000,"RECEIPT_CAP")
            try:r=json.loads(w.read_bytes(path,65536).decode("utf-8-sig"))
            except (ValueError,TypeError,OSError):continue
            if not isinstance(r,dict):continue
            key=rev.get(w.signature(r.get("source"),r.get("params")))
            if key is None:continue
            try:
                rec=normalized_receipt(r,key)
                raw=w.receipt_body(path,key,rec)
                result=inspector(key,raw)
                found[key][rec["raw_sha256"]]=(raw,rec,result)
                if set(r)!=FIELDS:legacy[key]+=1
            except (ValueError,TypeError,KeyError,ArithmeticError,OSError) as exc:
                errors[key][w.tech.error_code(exc)]+=1
    return found,errors,legacy

def flow_digest(raw):
    day,m,_=FLOW
    w.inspect(FLOW,raw)
    z=Windows([day]);z.consume(m,day,w.inst.decode(raw))
    return z.report()[m]["arithmetic_rows_sha256"]

def replay_prior(folder,by):
    out={}
    for key,r in by.items():
        if r["status"] not in GOOD:continue
        path=folder/("-".join(key)+".receipt.json")
        rec=json.loads(w.read_bytes(path,65536).decode("utf-8-sig"))
        require(rec=={k:r[k] for k in FIELDS},"PRIOR_RECEIPT_BINDING")
        raw=w.receipt_body(path,key,rec);res=w.inspect(key,raw)
        require(all(r[k]==v for k,v in res.items()),"PRIOR_SEMANTIC_BINDING")
        out[key]=(raw,rec,res)
    require(len(out)==14,"PRIOR_REPLAY_COUNT")
    return out

def resume(dest,admitted,found,errors,legacy,*,fetcher=w.fetch,inspector=w.inspect,
           fingerprint=flow_digest,pause=time.sleep,clock=lambda:datetime.now(timezone.utc)):
    plan=w.jobs()
    require(len(admitted)==14 and not set(admitted)&set(REVIEW),"REPLAY_SCOPE")
    require(FLOW_PIN in found[FLOW],"PRIOR_VALID_FLOW_MISSING")
    # Never pick an arbitrary valid conflicting receipt.
    require(len(found[FULL])<=1,"FULL_VALID_CONFLICT")
    original_flow=fingerprint(found[FLOW][FLOW_PIN][0])
    require(all(fingerprint(z[0])==original_flow for z in found[FLOW].values()),"FLOW_VALID_CONFLICT")
    dest.mkdir(exist_ok=False)
    rows={};attempts=0;stopped=False;legacy_reused=0
    for key,z in admitted.items():
        rows[key]={**w.capture(dest,key,*z),"reuse_mode":"PINNED_PRIOR"}
    if found[FULL]:
        z=next(iter(found[FULL].values()))
        rows[FULL]={**w.capture(dest,FULL,*z),"reuse_mode":"REVALIDATED_LEGACY"}
        legacy_reused=1
    for key in (FULL,FLOW,*[k for k in plan if k not in REVIEW]):
        if key in rows:continue
        base=dict(zip(("date","market","kind"),key))
        if stopped:
            rows[key]={**base,"status":"MISSING_OR_NOT_REQUESTED"};continue
        if attempts:pause(w.INTERVAL)
        attempts+=1
        try:
            url,params=plan[key];raw=fetcher(url,params)
            require(isinstance(raw,bytes) and 0<len(raw)<=w.MAX,"BODY_SIZE")
            stamp=clock()
            require(stamp.utcoffset()==timedelta(0) and stamp.astimezone(w.TW).date()>date.fromisoformat(key[0]),"CAPTURE_TIME")
            rec={"source":url,"params":params,"raw_sha256":hashlib.sha256(raw).hexdigest(),
                "size":len(raw),"captured_at_utc":stamp.isoformat()}
            row=w.capture(dest,key,raw,rec,{})
            res=inspector(key,raw)
            if key==FLOW:require(fingerprint(raw)==original_flow,"FLOW_ROW_DIGEST_CHANGED")
            rows[key]={**row,**res,"reuse_mode":"FRESH_SOURCE",
                **({"prior_valid_arithmetic_digest_matched":True} if key==FLOW else {})}
        except (ValueError,TypeError,KeyError,ArithmeticError,OSError) as exc:
            rows[key]={**base,"status":"SOURCE_REVIEW","error_type":type(exc).__name__,
                "error_code":w.tech.error_code(exc)}
            stopped=True
        print("V113D4.1",*key,rows[key]["status"],flush=True)
    entries=[rows[k] for k in plan];good=sum(r["status"] in GOOD for r in entries)
    require(attempts<=31 and len(entries)==45,"REQUEST_BUDGET")
    return {"status":"V113D41_WEEK_SOURCE_CANDIDATES_COMPLETE" if good==45 else "V113D41_WEEK_SOURCE_REVIEW",
        "prior_sha256":PRIOR_SHA,"planned_source_jobs":45,"verified_source_candidates":good,
        "prior_receipts_replayed":14,"legacy_source_reused":legacy_reused,
        "http_request_attempts":attempts,"automatic_retries":0,"request_interval_seconds":w.INTERVAL,
        "old_review_diagnostics":[{"date":k[0],"market":k[1],"kind":k[2],
            "valid_hashes":sorted(found[k]),"invalid_receipt_errors":dict(errors[k]),
            "legacy_receipts_revalidated":legacy[k]} for k in REVIEW],
        "old_receipts_unchanged":True,"independent_trading_calendar_verified":False,
        "corporate_action_coverage_verified":False,"historical_publication_time_verified":False,
        "eligible_roster_verified":False,"feature_recomputation_executed":False,
        "model_fit_runs":0,"approved_training_rows":0,"approved_total_return_rows":0,
        "actual_predictions_issued":0,"production_neon_writes":0,"line_messages_sent":0,
        "orders_submitted":0,"trade_authorized":False,"model_release":"BLOCKED","entries":entries}

def main():
    p=argparse.ArgumentParser(description=__doc__)
    for n in ("root","prior","output"):p.add_argument("--"+n,type=Path,required=True)
    p.add_argument("--retrieve",action="store_true",required=True)
    x=p.parse_args();root=x.root.absolute();prior=x.prior.absolute();dest=x.output.absolute()
    require(prior.parent==root==dest.parent and prior.name.startswith("v113d4-week-sources-")
        and dest.name.startswith("v113d41-week-sources-") and not dest.exists() and not dest.is_symlink()
        and not any(w.d.v.p._is_reparse(q) or not q.is_dir() or (q/".git").exists()
        for q in (root,prior,*root.parents)),"PRIVATE_SCOPE")
    require(shutil.disk_usage(root).free>1024**3,"FREE_SPACE")
    report=w.d.v.c.b.a.pinned(prior/"report.json",PRIOR_SHA,4*1024*1024)
    admitted=replay_prior(prior,prior_rows(report))
    found,errors,legacy=old_reviews(root)
    r=resume(dest,admitted,found,errors,legacy)
    w.d.e.t.write_once(dest/"report.json",w.d.e.t.json_bytes(r))
    print(json.dumps(r,indent=2,allow_nan=False));print(dest/"report.json")

if __name__=="__main__":main()
