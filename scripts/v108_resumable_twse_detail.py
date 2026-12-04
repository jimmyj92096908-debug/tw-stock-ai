"""Bounded resumable listed ex-event detail evidence. No model admission."""
import argparse
from collections import Counter,defaultdict
from datetime import datetime,timezone
import json
from pathlib import Path
import shutil
import time
import requests
from scripts import v108_twse_detail_units as i

g=i.g;e=i.e;p=i.p
require=p.require
PARENT_SHA="d459c0807ec915302a88e9e431803d41fd6c9da6afebe3be8009f6848283e647"
MAX_REQUESTS=24
MAX_STORE=512*1024**2
MIN_FREE=1024**3
RECEIPT_KEYS=("identity","source","params","captured_at_utc","response_sha256","bytes")

def gate(path):
    raw=p.read_bounded(path,p.MAX)
    require(p.sha(raw)==PARENT_SHA,"PARENT_SHA")
    r=e.d.c.decode(raw)
    require(r["status"]=="V108I_DETAIL_UNIT_REVIEW_COMPLETE" and r["parent_report_sha256"]==i.PARENT_SHA
        and r["economics_candidate_sha256"]==e.PIN and r["raw_replies_reverified"]==r["explicit_cash_unit_candidates"]==r["simple_economics_candidates"]==5
        and r["date_verified_candidates"]==0 and len(r["results"])==5
        and r["original_receipts_unchanged"] is True
        and r["approved_training_rows"]==r["approved_total_return_rows"]==r["http_requests"]==r["production_neon_writes"]==r["line_messages_sent"]==0
        and r["model_release"]=="BLOCKED","PARENT_GATE")
    require([tuple(x["identity"]) for x in r["results"]]==list(g.PLAN),"PILOT_IDENTITIES")
    return r

def plan(targets):
    # Interleave year and type; fixed order independent of future returns.
    groups=defaultdict(list)
    for ident in sorted(targets,key=lambda x:(x[2],x[1],x[3])):
        groups[ident[2][:4],ident[3]].append(ident)
    keys=sorted(groups)
    return [groups[k][n] for n in range(max(map(len,groups.values()),default=0))
            for k in keys if n<len(groups[k])]

def stem(ident):
    return ident[1]+"-"+ident[2]

def classify(raw,ident,src):
    try:
        x=i.candidate(raw,ident,src)
    except (ValueError,KeyError,TypeError,ArithmeticError) as exc:
        return {"identity":list(ident),"status":"SCHEMA_REVIEW","error_type":type(exc).__name__,
            "response_date_verified":False,"historical_available_at":None,
            "entitlement_verified":False,"model_admitted":False}
    # The observed group-heading field is blank. A nonblank value is not silently ignored.
    if x["raw_economic_fields"][i.FIELDS[3]]!="":
        x["simple_economics_candidate"]=False
        x["simple_reference_arithmetic"]="NOT_EVALUATED"
        x["simple_reference_residual"]=None
        x["status"]="GROUP_HEADING_REVIEW"
    return x

def read_job(folder,ident,src):
    require(folder.is_dir() and not p._is_reparse(folder),"JOB_DIRECTORY")
    require({x.name for x in folder.iterdir()}=={"source.raw","receipt.json"},"INCOMPLETE_JOB_REVIEW")
    rec=e.d.c.decode(p.read_bounded(folder/"receipt.json",p.MAX))
    require(set(rec)==set(RECEIPT_KEYS) and rec["identity"]==list(ident) and rec["source"]==g.URL
        and rec["params"]==g.params(ident),"RECEIPT_SCOPE")
    require(datetime.fromisoformat(rec["captured_at_utc"]).utcoffset().total_seconds()==0,"UTC")
    raw=p.read_bounded(folder/"source.raw",g.MAX)
    require(len(raw)==rec["bytes"] and p.sha(raw)==rec["response_sha256"],"RAW_HASH")
    return {**rec,**classify(raw,ident,src)}

def run(root,parent,ledger,store,*,limit=MAX_REQUESTS,fetcher=g.fetch,pause=time.sleep):
    root,parent,ledger,store=map(lambda x:Path(x).absolute(),(root,parent,ledger,store))
    require(root==parent.parent==ledger.parent==store.parent and store.name=="v108j-twse-detail-store"
        and not any(p._is_reparse(x) or not x.is_dir() or (x/".git").exists() for x in (root,ledger,*root.parents)),"PRIVATE_SCOPE")
    require(type(limit) is int and 1<=limit<=MAX_REQUESTS,"REQUEST_BUDGET")
    pilot=gate(parent)
    targets={}
    for x in e.load(ledger):
        ident=tuple(x["identity"])
        if ident[0]!="twse" or ident[3]=="CAPITAL_REDUCTION":continue
        require(x["status"]=="DETAIL_POINTER_ONLY" and x["variants"][0]["candidate"]["detail_query_date_candidate"]==ident[2],"TARGET_POINTER")
        targets[ident]=x["variants"][0]["candidate"]
    require(len(targets)==4586 and set(g.PLAN)<=set(targets),"TARGET_COUNT")
    remaining={k:v for k,v in targets.items() if k not in g.PLAN}
    by_stem={stem(k):k for k in remaining}
    require(len(by_stem)==len(remaining)==4581,"JOB_COLLISION")
    store.mkdir(exist_ok=True)
    require(store.is_dir() and not p._is_reparse(store),"STORE_SCOPE")
    lock=store/".run-lock"
    lock.mkdir(exist_ok=False)
    try:
        results={};size=0
        for folder in sorted(store.iterdir()):
            if folder==lock:continue
            require(folder.name in by_stem,"UNKNOWN_JOB")
            ident=by_stem[folder.name]
            x=read_job(folder,ident,remaining[ident]);results[ident]=x
            size+=sum(f.stat().st_size for f in folder.iterdir())
        require(size<=MAX_STORE,"STORE_CAP")
        prior=len(results);attempts=0;blocked=None;source_review=None
        for ident,x in results.items():
            if x["status"]!="EXPLICIT_CASH_UNIT_CANDIDATE":
                source_review={"identity":list(ident),"status":x["status"]};break
        for ident in plan(remaining):
            if ident in results:continue
            if attempts>=limit or source_review is not None:break
            require(size+g.MAX+16384<=MAX_STORE and shutil.disk_usage(root).free>=MIN_FREE+g.MAX,"CAPACITY")
            if attempts:pause(5)
            attempts+=1
            # A reserved directory survives unexpected interruptions; no silent retry.
            folder=store/stem(ident);folder.mkdir(exist_ok=False)
            try:
                raw=fetcher(ident)
                require(isinstance(raw,bytes) and 0<len(raw)<=g.MAX,"RESPONSE_CAP")
                rec={"identity":list(ident),"source":g.URL,"params":g.params(ident),
                    "captured_at_utc":datetime.now(timezone.utc).isoformat(),
                    "response_sha256":p.sha(raw),"bytes":len(raw)}
                with (folder/"source.raw").open("xb") as fp:fp.write(raw)
                p.write_json(folder/"receipt.json",rec)
                x=read_job(folder,ident,remaining[ident])
                results[ident]=x
                size+=sum(f.stat().st_size for f in folder.iterdir())
                print(f"V108J {len(results)}/4581 {ident[1]} {ident[2]} {x['status']}",flush=True)
                if x["status"]!="EXPLICIT_CASH_UNIT_CANDIDATE":
                    source_review={"identity":list(ident),"status":x["status"]};break
            except (ValueError,OSError,requests.RequestException) as exc:
                blocked={"identity":list(ident),"error_type":type(exc).__name__}
                print("V108J STOP: reserved job requires review",flush=True)
                break
        counts=Counter(x["status"] for x in results.values())
        arith=Counter(x.get("simple_reference_arithmetic","NOT_EVALUATED") for x in results.values())
        require(len(results)==prior+attempts-int(blocked is not None),"ATTEMPT_CONSERVATION")
        return {"status":"V108J_BATCH_REVIEW" if blocked or source_review else "V108J_BATCH_COMPLETE",
            "parent_report_sha256":PARENT_SHA,"economics_candidate_sha256":e.PIN,
            "total_twse_ex_targets":4586,"prior_pilot_candidates":5,"batch_target_count":4581,
            "prior_saved_jobs":prior,"http_request_attempts":attempts,"new_saved_jobs":len(results)-prior,
            "saved_jobs":len(results),"remaining_jobs":4581-len(results),"store_bytes":size,
            "status_counts":dict(counts),"reference_arithmetic_counts":dict(arith),
            "simple_economics_candidates":sum(x.get("simple_economics_candidate") is True for x in results.values()),
            "explicit_cash_candidates":sum(x.get("cash_per_share_candidate") is not None for x in results.values()),
            "date_verified_candidates":0,"blocked_job":blocked,"source_review":source_review,
            "no_automatic_retries":True,"request_date_not_response_date_proof":True,
            "historical_coverage_verified":False,"historical_announcement_vintage_verified":False,
            "approved_total_return_rows":0,"approved_training_rows":0,"production_neon_writes":0,
            "line_messages_sent":0,"trade_authorized":False,"model_release":"BLOCKED"}
    finally:
        lock.rmdir()

def main():
    ap=argparse.ArgumentParser(description=__doc__)
    for n in ("root","parent","ledger","store","output"):ap.add_argument("--"+n,type=Path,required=True)
    ap.add_argument("--limit",type=int,default=MAX_REQUESTS)
    ap.add_argument("--retrieve",action="store_true",required=True)
    x=ap.parse_args()
    require(x.output.absolute().parent==x.root.absolute() and x.output.suffix==".json"
        and not x.output.exists() and not x.output.is_symlink(),"OUTPUT_SCOPE")
    r=run(x.root,x.parent,x.ledger,x.store,limit=x.limit)
    p.write_json(x.output,r)
    print(json.dumps(r,ensure_ascii=False,indent=2,allow_nan=False));print(x.output)

if __name__=="__main__":main()
