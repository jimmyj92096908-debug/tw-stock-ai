"""Resumable TWSE sector index research, with immutable source receipts."""
import argparse
from collections import Counter
from datetime import datetime,timezone
import json
from pathlib import Path
import shutil
import time
import requests
from scripts import v110_sector_index_source_pilot as a

p=a.p
require=p.require
decode=a.decode
PILOT_SHA="bf954d7b6a54495fb75b99c6cc270bc14c44a72d8110f83e1b85c8347c30524c"
PILOT_DATES=("2021-11-23","2024-05-29","2026-11-27")
PILOT_HASHES=(a.FIRST_SHA,"b2b1f3f033629c3ceb21d3ab099936e8d728e5d7f8ac5cc086ff9f487fcf40b6",
    "e49717026665395177e0820abf01ca1b93678b7c8ff122fa0186fe0f8439edc0")
PILOT_SIZES=(19759,28315,28704)
MAX_REQUESTS=24
MAX_STORE=128*1024**2
MIN_FREE=1024**3
RECEIPT_MAX=65536
STORE="v110b-sector-history-cache"
GOOD="PRICE_SECTOR_CANDIDATES"

def gate(folder,idx):
    raw=p.read_bounded(folder/"report.json",p.MAX)
    require(p.sha(raw)==PILOT_SHA,"PILOT_SHA")
    r=decode(raw)
    require(r["status"]=="V110A_SECTOR_PILOT_COMPLETE" and r["parent_report_sha256"]==a.PARENT_SHA
        and r["prior_report_sha256"]==a.PRIOR_SHA and r["planned_dates"]==list(PILOT_DATES)
        and r["calendar_sha256"]==a.e.b.a.e.d.a.h.g.f.EXPECTED_HASH
        and r["replayed_dates"]==1 and r["http_request_attempts"]==2 and r["matched_dates"]==3
        and r["sector_candidate_rows"]==95 and len(r["results"])==3
        and r["approved_training_rows"]==r["approved_total_return_rows"]==r["model_fit_runs"]==0
        and r["production_neon_writes"]==r["line_messages_sent"]==0 and r["trade_authorized"] is False
        and r["model_release"]=="BLOCKED","PILOT_GATE")
    out={}
    for day,h,n,count,old in zip(PILOT_DATES,PILOT_HASHES,PILOT_SIZES,(29,33,33),r["results"]):
        rec=decode(p.read_bounded(folder/(day+".receipt.json"),RECEIPT_MAX))
        data=p.read_bounded(folder/(day+".raw.json"),a.MAX_RAW)
        require(rec["sha256"]==h and rec["bytes"]==n,"PILOT_PIN")
        x=check(rec,data,day,idx[day])
        require(old=={**rec,**x} and x["status"]==GOOD and x["sector_count"]==count,"PILOT_PARITY")
        out[day]=(rec,x)
    return out

def check(rec,raw,day,benchmark):
    require(set(rec)=={"date","source","params","captured_at_utc","bytes","sha256"}
        and rec["date"]==day and rec["source"]==a.URL and rec["params"]==a.params(day)
        and len(raw)==rec["bytes"] and 0<len(raw)<=a.MAX_RAW and p.sha(raw)==rec["sha256"],"RECEIPT_PARITY")
    require(datetime.fromisoformat(rec["captured_at_utc"]).utcoffset().total_seconds()==0,"UTC")
    return a.profile(raw,day,benchmark)

def read_job(folder,day,benchmark):
    require(folder.is_dir() and not p._is_reparse(folder)
        and {x.name for x in folder.iterdir()}=={"source.raw","receipt.json"},"INCOMPLETE_JOB_REVIEW")
    rec=decode(p.read_bounded(folder/"receipt.json",RECEIPT_MAX))
    raw=p.read_bounded(folder/"source.raw",a.MAX_RAW)
    return rec,check(rec,raw,day,benchmark)

def save_job(folder,day,benchmark,raw):
    require(isinstance(raw,bytes) and 0<len(raw)<=a.MAX_RAW,"RESPONSE_CAP")
    rec={"date":day,"source":a.URL,"params":a.params(day),"captured_at_utc":datetime.now(timezone.utc).isoformat(),
        "bytes":len(raw),"sha256":p.sha(raw)}
    folder.mkdir(exist_ok=False)
    with (folder/"source.raw").open("xb") as f:f.write(raw)
    p.write_json(folder/"receipt.json",rec)
    return read_job(folder,day,benchmark)

def batch(store,cal,idx,prior,limit,*,fetcher=a.fetch,pause=time.sleep,disk_usage=shutil.disk_usage):
    require(type(limit) is int and 0<=limit<=MAX_REQUESTS,"REQUEST_BUDGET")
    require(store.is_dir() and not p._is_reparse(store),"CACHE_SCOPE")
    require(list(cal)==sorted(set(cal)) and set(cal)==set(idx) and set(prior)<=set(cal),"CALENDAR")
    records=dict(prior);size=0
    for folder in sorted(store.iterdir()):
        day=folder.name
        require(day in idx and day not in prior,"UNEXPECTED_CACHE_JOB")
        records[day]=read_job(folder,day,idx[day])
        size+=sum(f.stat().st_size for f in folder.iterdir())
        require(size<=MAX_STORE,"CACHE_CAP")
    before=len(records);attempts=0
    stop=next(("SOURCE_REVIEW:"+d for d,(_,x) in sorted(records.items()) if x["status"]!=GOOD),None)
    for day in cal:
        if stop or attempts>=limit:break
        if day in records:continue
        if size+a.MAX_RAW+RECEIPT_MAX>MAX_STORE or disk_usage(store).free<MIN_FREE+a.MAX_RAW+RECEIPT_MAX:
            stop="CAPACITY_LIMIT";break
        if attempts:pause(5)
        attempts+=1
        try:raw=fetcher(day)
        except (ValueError,OSError,requests.RequestException) as ex:
            stop="TRANSPORT_"+type(ex).__name__;break
        rec,x=save_job(store/day,day,idx[day],raw)
        records[day]=(rec,x);size+=sum(f.stat().st_size for f in (store/day).iterdir())
        print("V110B",len(records),"/",len(cal),day,x["status"],x.get("sector_count",0),flush=True)
        if x["status"]!=GOOD:stop="SOURCE_REVIEW:"+day;break
    good={d:x for d,(_,x) in records.items() if x["status"]==GOOD}
    labels=Counter(k for x in good.values() for k in x["sector_closes"])
    ignored=Counter(k for x in good.values() for k in x["unclassified_index_labels"])
    prefix=0
    for d in cal:
        if d not in good:break
        prefix+=1
    return {"status":"V110B_SOURCE_REVIEW" if stop else "V110B_HISTORY_COMPLETE" if len(good)==len(cal) else "V110B_BATCH_COMPLETE",
        "reference_sessions":len(cal),"pilot_dates_replayed":len(prior),"previous_saved_dates":before,
        "new_saved_dates":len(records)-before,"saved_dates":len(records),"matched_dates":len(good),
        "remaining_dates":len(cal)-len(good),"contiguous_matched_prefix_sessions":prefix,
        "http_request_attempts":attempts,"cache_bytes":size,"stop_reason":stop,
        "sector_candidate_rows":sum(labels.values()),"sector_label_session_counts":dict(sorted(labels.items())),
        "unclassified_label_session_counts":dict(sorted(ignored.items())),
        "status_counts":dict(Counter(x["status"] for _,x in records.values())),
        "manifest":[{"date":d,"sha256":rec["sha256"],"bytes":rec["bytes"],"status":x["status"],
            **({"sector_count":x["sector_count"]} if x["status"]==GOOD else {"review":x})}
            for d,(rec,x) in sorted(records.items())]}

def run(root,parent,pilot,supplement,limit):
    root,parent,pilot,supplement=map(lambda x:Path(x).absolute(),(root,parent,pilot,supplement))
    require(root==parent.parent==pilot.parent==supplement.parent and not any(p._is_reparse(x)
        or not x.is_dir() or (x/".git").exists() for x in (root,pilot,supplement,*root.parents)),"PRIVATE_SCOPE")
    r=a.gate(parent);cal,src=a.e.b.a.e.d.a.h.g.f.resolve_calendar(root,supplement)
    require([x["date"] for x in r["rows"]]==list(cal) and a.plan(cal)==list(PILOT_DATES),"CALENDAR_PARITY")
    idx={x["date"]:a.e.c.numeric(x["taiex_metrics"]["close"]) for x in r["rows"]}
    prior=gate(pilot,idx);store=root/STORE
    if not store.exists():store.mkdir(exist_ok=False)
    require(store.is_dir() and not p._is_reparse(store),"CACHE_SCOPE")
    lock=root/(STORE+".lock")
    with lock.open("xb") as f:f.write(b"V110B single writer\n")
    try:result=batch(store,cal,idx,prior,limit)
    finally:lock.unlink()
    return {**result,"parent_report_sha256":a.PARENT_SHA,"pilot_report_sha256":PILOT_SHA,
        "calendar_sha256":r["calendar_sha256"],"calendar_supplement_directory":src,
        "source":a.URL,"sector_labels_not_historical_memberships":True,"overlapping_index_groups_not_disjoint":True,
        "price_index_not_total_return":True,"historical_sector_membership_verified":False,
        "historical_availability_verified":False,"historical_roster_verified":False,"tpex_sector_history_verified":False,
        "approved_training_rows":0,"approved_total_return_rows":0,"model_fit_runs":0,
        "production_neon_writes":0,"line_messages_sent":0,"trade_authorized":False,"model_release":"BLOCKED"}

def main():
    ap=argparse.ArgumentParser(description=__doc__)
    for n in ("root","parent","pilot","supplement","output"):ap.add_argument("--"+n,type=Path,required=True)
    ap.add_argument("--limit",type=int,default=24);ap.add_argument("--retrieve",action="store_true",required=True)
    x=ap.parse_args()
    require(x.output.absolute().parent==x.root.absolute() and x.output.suffix==".json"
        and not x.output.exists() and not x.output.is_symlink(),"OUTPUT_SCOPE")
    r=run(x.root,x.parent,x.pilot,x.supplement,x.limit)
    p.write_json(x.output,r)
    print(json.dumps({**r,"manifest":[z for z in r["manifest"] if z["status"]!=GOOD]},ensure_ascii=False,indent=2,allow_nan=False))
    print(x.output)
if __name__=="__main__":main()
