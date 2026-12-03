"""Resumable bounded four-source credit/SBL history research.
Use only frozen calendar sessions, immutable raw receipts and encrypted per-job
records. Existing incomplete or blocked jobs require manual review, never retry.
"""
import argparse
from collections import Counter
from datetime import date,datetime,timezone
import hashlib
import hmac
import json
import os
from pathlib import Path
import shutil
import time
from scripts import v84_twse_credit_sbl_history_pilot as v84
from scripts import v85_credit_continuity_diagnostics as v85
from scripts import v86_tpex_history_source_pilot as v86
from scripts import v87_tpex_history_semantic_replay as v87
from scripts.v51_issuer_depth import load_frozen_calendar
from scripts.v51_tdcc_probe import roster_from_archive
from scripts.v51_next_lagged_chip import seal,open_state,MAX_STATE
from scripts.v51_daily_bundle import file_meta
from scripts.v51_continuation_seed import _is_reparse,secret_from_key
from scripts.v67_validation_research_bounds import require

PARENT="v87-tpex-history-semantic-20261203-125959-874.v51seed"
PIN="d94501cd46dd361d7a3d96639dcf52dac4143cec42d01c41585946addee17b9b"
SIZE=617848
STORE="v88-credit-history"
MARKETS=("twse","tpex")
KINDS=("credit","sbl")
MAX_REQUESTS=40
MAX_DAYS=20
MAX_STORE=4*1024**3
MIN_FREE=1024**3
RESERVE=v86.MAX+MAX_STATE+4096
SCHEMA="V88_HISTORY_JOB_V1"

def plan(cal,start,end):
    require(start in cal and end in cal and start<=end,"CALENDAR_SCOPE")
    days=[d for d in cal if start<=d<=end]
    require(0<len(days)<=MAX_DAYS and days==sorted(set(days)),"WINDOW_LIMIT")
    return [(d,m,k) for d in days for m in MARKETS for k in KINDS]

def job(d,m,k):
    require(date.fromisoformat(d).isoformat()==d and m in MARKETS and k in KINDS,"JOB")
    if m=="twse":
        return v84.job(k,d)
    day=date.fromisoformat(d)
    return v86.URLS[k],{"l":"zh-tw","o":"json","d":f"{day.year-1911:03d}/{day.month:02d}/{day.day:02d}"}

def parse(raw,d,m,k,roster):
    return v84.parse(k,raw,d,roster) if m=="twse" else v87.parse(raw,d,k,roster)

def seeds(root,secret,roster):
    obj,folder=v85.verify_parent(root,secret)
    batches=obj["batches"]
    receipts=obj["report"]["source_receipts"]
    require(len(batches)==len(receipts)==10,"V84_COUNT")
    out={}
    for b,x in zip(batches,receipts,strict=True):
        d,k=b["date"],b["kind"]
        rows,_=v85.replay_batch(folder,x,b,roster)
        raw=v85.safe_read(folder/(d+"-"+k+".json"),v86.MAX)
        require(hashlib.sha256(raw).hexdigest()==x["sha256"],"V84_REPLAY_PIN")
        out[d,"twse",k]=(rows,raw,x["sha256"],x["captured_at_utc"],"V84")
    p=root/PARENT
    raw=v85.safe_read(p,MAX_STATE+100)
    require(len(raw)==SIZE and hashlib.sha256(raw).hexdigest()==PIN,"V87_PIN")
    obj=open_state(raw,hmac.digest(secret,b"V87 TPEx historical semantic replay v1","sha256"))
    report=obj["report"]
    require(obj["schema"]=="V87_TPEX_HISTORY_SEMANTIC_REPLAY_V1" and obj["research_only"] is True
            and report["status"]=="V87_TPEX_HISTORY_SEMANTIC_REPLAY_COMPLETE"
            and report["control_value_parity_verified"] is True
            and report["v86_archive_sha256"]==v87.PIN and report["approved_training_rows"]==0
            and report["model_release"]=="BLOCKED" and report["trade_authorized"] is False,"V87_SCOPE")
    data=v87.replay(root,secret)
    require(len(obj["batches"])==len(data)==4,"V87_COUNT")
    folder=root/(Path(v87.PARENT).stem+"-sources")
    for b in obj["batches"]:
        d,k=b["date"],b["kind"]
        raw=data[d,k]
        rows,stats=v87.parse(raw,d,k,roster)
        require(rows==b["rows"] and stats==report["batches"][d+"_"+k],"V87_REPLAY")
        x=v85.read_json(folder/(d+"-"+k+".receipt.json"))
        out[d,"tpex",k]=(rows,raw,x["sha256"],x["captured_at_utc"],"V87")
    require(len(out)==14,"SEED_COUNT")
    return out

def fetch(d,m,k):
    import requests
    url,params=job(d,m,k)
    with requests.get(url,params=params,headers={"User-Agent":"TaiwanStockResearch/1.0","Accept":"application/json"},
                      timeout=(15,60),allow_redirects=False,stream=True) as r:
        require(r.status_code==200,"HTTP_STATUS_"+str(r.status_code))
        raw=bytearray()
        for chunk in r.iter_content(65536):
            raw.extend(chunk)
            require(len(raw)<=v86.MAX,"RESPONSE_LIMIT")
    require(bool(raw),"EMPTY_RESPONSE")
    return bytes(raw)

def key_for(secret):
    return hmac.digest(secret,b"V88 per-job history evidence v1","sha256")

def load_job(folder,j,key,roster):
    d,m,k=j
    p=folder/"record.v51seed"
    require(not _is_reparse(folder) and p.is_file() and not _is_reparse(p),"INCOMPLETE_JOB_REVIEW")
    obj=open_state(v85.safe_read(p,MAX_STATE+100),key)
    r=obj["receipt"]
    url,params=job(*j)
    require(obj["schema"]==SCHEMA and obj["research_only"] is True and r["job"]==list(j)
            and r["url"]==url and r["params"]==params,"JOB_IDENTITY")
    require(r["status"]=="PARSED","BLOCKED_JOB_REVIEW")
    raw=v85.safe_read(folder/"source.json",v86.MAX)
    require(len(raw)==r["bytes"] and hashlib.sha256(raw).hexdigest()==r["sha256"],"JOB_RAW_PIN")
    stamp=datetime.fromisoformat(r["captured_at_utc"])
    require(stamp.utcoffset() is not None and stamp.astimezone(v84.credit.TW).date().isoformat()>d,"JOB_TIME")
    rows,stats=parse(raw,d,m,k,roster)
    require(rows==obj["rows"] and stats==r["stats"] and stats["candidate_rows"]>0,"JOB_REPLAY")
    return rows,r

def capture(folder,j,key,roster):
    d,m,k=j
    url,params=job(*j)
    folder.mkdir(exist_ok=False)
    r={"job":list(j),"url":url,"params":params,"status":"BLOCKED"}
    rows=[]
    try:
        raw=fetch(*j)
        stamp=datetime.now(timezone.utc).isoformat()
        with (folder/"source.json").open("xb") as f:
            f.write(raw)
            f.flush()
            os.fsync(f.fileno())
        require(v85.safe_read(folder/"source.json",v86.MAX)==raw,"RAW_READBACK")
        r.update(captured_at_utc=stamp,bytes=len(raw),sha256=hashlib.sha256(raw).hexdigest())
        rows,stats=parse(raw,d,m,k,roster)
        require(stats["candidate_rows"]>0,"NO_CANDIDATES")
        r.update(status="PARSED",stats=stats)
    except Exception as exc:
        import re
        r.update(error_type=type(exc).__name__,error_code=str(exc) if re.fullmatch(r"[A-Z0-9_]+",str(exc)) else "SOURCE_REVIEW")
        rows=[]
    obj={"schema":SCHEMA,"research_only":True,"receipt":r,"rows":rows,
         "sealed_at_utc":datetime.now(timezone.utc).isoformat()}
    path=folder/"record.v51seed"
    sha=seal(path,key,obj)
    raw=v85.safe_read(path,MAX_STATE+100)
    require(hashlib.sha256(raw).hexdigest()==sha and open_state(raw,key)==obj,"JOB_SEAL_READBACK")
    return rows,r

def usage(store):
    total=0
    for p in store.rglob("*"):
        require(not _is_reparse(p),"STORE_REPARSE")
        if p.is_file():
            total+=p.stat().st_size
    return total

def transition(old,new,m,k,roster):
    a,b=v85.index(old),v85.index(new)
    counts={}
    for cur,prev in v85.PAIRS[k]:
        c=Counter()
        for sid,market in roster.items():
            if market!=m:
                continue
            x=a.get(sid,{}).get(cur)
            y=b.get(sid,{}).get(prev)
            c["MISSING_ENDPOINT" if x is None or y is None else "MATCH" if x==y else "DIFFERENT"]+=1
        counts[cur]=dict(c)
    return counts

def run(root,supplement,secret,start,end,budget):
    require(type(budget) is int and 0<=budget<=MAX_REQUESTS,"REQUEST_BUDGET")
    cal=load_frozen_calendar(root,supplement)
    jobs=plan(cal,start,end)
    require(datetime.now(v84.credit.TW).date()>date.fromisoformat(end),"TIME_GATE")
    roster=roster_from_archive(root,secret)
    require(len(roster)==1429 and sum(m=="twse" for m in roster.values())==901
            and not {"1589","1808"}&set(roster),"ROSTER")
    known=seeds(root,secret,roster)
    store=root/STORE
    store.mkdir(exist_ok=True)
    require(not _is_reparse(store),"STORE_REPARSE")
    lock=store/"RUN_LOCK"
    lock.mkdir(exist_ok=False)
    try:
        return execute(store,jobs,budget,known,roster,key_for(secret))
    finally:
        lock.rmdir()

def execute(store,jobs,budget,known,roster,key):
    used=usage(store)
    attempts=0
    done={}
    stats=[]
    failure=None
    for j in jobs:
        d,m,k=j
        folder=store/(d+"-"+m+"-"+k)
        try:
            if j in known:
                require(not folder.exists() and not folder.is_symlink(),"SEED_CACHE_COLLISION")
                rows,raw,sha,stamp,origin=known[j]
                new,meta=parse(raw,d,m,k,roster)
                require(rows==new,"SEED_REPLAY")
                r={"status":"PARSED","sha256":sha,"captured_at_utc":stamp,"stats":meta}
            elif folder.exists() or folder.is_symlink():
                rows,r=load_job(folder,j,key,roster)
                origin="V88_CACHE"
            elif attempts>=budget:
                continue
            else:
                require(used+RESERVE<=MAX_STORE and shutil.disk_usage(store).free>=MIN_FREE+RESERVE,"STORAGE_GATE")
                if attempts:
                    time.sleep(5)
                attempts+=1
                rows,r=capture(folder,j,key,roster)
                origin="NEW"
                used+=usage(folder)
                if r["status"]!="PARSED":
                    failure={"job":list(j),"error_code":r.get("error_code","SOURCE_REVIEW")}
                    break
                rows,r=load_job(folder,j,key,roster)
            done[j]=rows
            stats.append({"job":list(j),"origin":origin,"sha256":r["sha256"],
                          "captured_at_utc":r["captured_at_utc"],"stats":r["stats"]})
            print(d,m,k,origin,"PARSED",flush=True)
        except (ValueError,OSError,KeyError,TypeError) as exc:
            import re
            failure={"job":list(j),"error_type":type(exc).__name__,
                     "error_code":str(exc) if re.fullmatch(r"[A-Z0-9_]+",str(exc)) else "CACHE_OR_SOURCE_REVIEW"}
            break
    days=sorted({j[0] for j in jobs})
    links=[]
    for d,e in zip(days,days[1:]):
        for m in MARKETS:
            for k in KINDS:
                if (d,m,k) in done and (e,m,k) in done:
                    links.append({"from":d,"to":e,"market":m,"kind":k,
                                  "counts":transition(done[d,m,k],done[e,m,k],m,k,roster)})
    complete=sum(all((d,m,k) in done for m in MARKETS for k in KINDS) for d in days)
    return {"status":"V88_HISTORY_WINDOW_COMPLETE" if len(done)==len(jobs) else
            "V88_HISTORY_WINDOW_BLOCKED" if failure else "V88_HISTORY_WINDOW_BUDGET_PAUSED",
            "dates":days,"planned_jobs":len(jobs),"completed_jobs":len(done),"complete_four_source_dates":complete,
            "http_request_attempts":attempts,"request_budget":budget,"source_origin_counts":dict(Counter(x["origin"] for x in stats)),
            "batches":stats,"adjacent_reference_session_checks":links,"first_failure":failure,
            "store_bytes":usage(store),"store_cap_bytes":MAX_STORE,"v87_archive_sha256":PIN,
            "v85_quarantine_preserved_not_applied_to_raw_candidates":True,"continuity_diagnostic_only":True,
            "no_automatic_retries":True,"no_missing_imputation":True,
            "historical_five_year_coverage_verified":False,"historical_publication_time_verified":False,
            "target_dates_roster_verified":False,"independent_time_verified":False,"units_independently_verified":False,
            "approved_training_rows":0,"approved_total_return_rows":0,"model_fit_runs":0,"actual_predictions_issued":0,
            "model_release":"BLOCKED","trade_authorized":False,"production_neon_writes":0,"line_messages_sent":0}

def main():
    p=argparse.ArgumentParser(description=__doc__)
    for n in ("root","calendar-supplement","vault","output"):
        p.add_argument("--"+n,type=Path,required=True)
    for n in ("start","end"):
        p.add_argument("--"+n,required=True)
    p.add_argument("--max-requests",type=int,required=True)
    a=p.parse_args()
    root,out=a.root.absolute(),a.output.absolute()
    require(out.parent==root and out.suffix==".json" and not out.exists() and not out.is_symlink()
            and not any(_is_reparse(x) or not x.is_dir() or (x/".git").exists() for x in (root,*root.parents)),"PRIVATE_OUTPUT")
    from scripts.twse_archive_key_vault import load_archive_key_hex
    secret=secret_from_key(load_archive_key_hex(a.vault))
    try:
        result=run(root,a.calendar_supplement.absolute(),secret,a.start,a.end,a.max_requests)
    finally:
        del secret
    v84.write_json(out,result)
    print(json.dumps(result,ensure_ascii=False,indent=2,allow_nan=False))
    if result["status"]!="V88_HISTORY_WINDOW_COMPLETE":
        raise SystemExit(2)

if __name__=="__main__":
    main()
