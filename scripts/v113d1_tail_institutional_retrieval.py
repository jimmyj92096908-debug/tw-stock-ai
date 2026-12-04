"""V113D.1: fixed ten-request institutional evidence capture, separate cache.

No existing files overwritten, no retries or fallback endpoints, no model
inference, no publication-time claim. Stop at first transport/schema error.
"""
import argparse
from datetime import datetime,timezone
import hashlib
import json
import os
from pathlib import Path
import time
from urllib.parse import urlencode
from urllib.request import build_opener,HTTPSHandler,Request
from scripts import v113d_tail_coverage_audit as d
from scripts import v51_institutional_gap_retrieve as r
from scripts import v51_institutional_gap_resume as tls
from scripts import v51_expanded_chip_join as j
from scripts.v51_institutional_gap_priority import date_sets

require=d.require
PARENT_SHA="85444958de05fdad47d942504ff3d11d46bd603af349b80eca2a24df773e62a7"
DATES=("2026-11-20","2026-11-23","2026-11-24","2026-11-25","2026-11-26")
PLAN=tuple((m,day) for day in DATES for m in ("twse","tpex"))
INTERVAL=20

def validate_parent(parent,cal):
    require(parent["status"]=="V113D_TAIL_COVERAGE_AUDIT_COMPLETE"
        and parent["baseline_feature_sha256"]==d.c.FEATURE_SHA
        and parent["historical_research_rows"]==d.c.TOTAL
        and parent["calendar_cutoff"]==cal[-1]=="2026-11-27"
        and len(cal)==1216 and cal==sorted(set(cal))
        and parent["latest_common_feature_date"]=="2026-11-20"
        and parent["missing_cache_dates_union"]=={m:list(DATES) for m in r.URLS}
        and parent["model_release"]=="BLOCKED" and parent["trade_authorized"] is False
        and parent["incremental_source_retrieval_executed"] is False
        and parent["actual_predictions_issued"]==0,"PARENT_SCOPE")
    for m,n in (("twse",932),("tpex",583)):
        z=parent["latest"][m]
        require(z["latest_institutional_cache_date"]=="2026-11-19"
            and z["missing_cache_dates_for_cutoff"]==list(DATES)
            and z["cutoff_rows"]["technical_rows"]==n
            and z["cutoff_rows"]["joined_feature_rows"]==0,"PARENT_TAIL_SCOPE")
    require(tuple(cal[-6:-1])==DATES,"CALENDAR_TAIL")

def preflight(root,cal,parent):
    validate_parent(parent,cal)
    base=date_sets(root,cal)
    old=j.repairs(root)
    for m in r.URLS:
        available=base|set(old[m])
        require(max(available)=="2026-11-19" and not set(DATES)&available,"OVERLAP_OR_TAIL_DRIFT")
    return r.tpex_template(root)

def fetch(m,params):
    url=r.URLS[m]+"?"+urlencode(params)
    opener=build_opener(HTTPSHandler(context=tls.tls_context()),tls.NoRedirect())
    req=Request(url,headers={"Accept":"application/json","User-Agent":"TwStockResearch/1.0"})
    with opener.open(req,timeout=35) as resp:
        require(resp.status==200 and resp.geturl()==url,"HTTP_ENDPOINT_OR_STATUS")
        raw=resp.read(r.MAX_BYTES+1)
    require(0<len(raw)<=r.MAX_BYTES,"RESPONSE_LIMIT")
    return raw

def write_once(path,raw):
    with path.open("xb") as f:
        f.write(raw);f.flush();os.fsync(f.fileno())
    require(path.read_bytes()==raw,"READBACK")

def json_bytes(obj):
    return (json.dumps(obj,ensure_ascii=True,sort_keys=True,indent=2,allow_nan=False)+"\n").encode("utf-8")

def retrieve(dest,template,*,fetcher=fetch,inspector=r.inspect,pause=time.sleep,
             clock=lambda:datetime.now(timezone.utc)):
    dest=Path(dest)
    dest.mkdir(exist_ok=False)
    entries=[]
    for m,day in PLAN:
        if entries:pause(INTERVAL)
        params=r.parameters(m,day,template)
        rec={"market":m,"date":day,"source":r.URLS[m],"params":params,"research_only":True}
        stem=f"{m}-{day}"
        try:
            raw=fetcher(m,params)
            require(isinstance(raw,bytes) and 0<len(raw)<=r.MAX_BYTES,"RESPONSE_LIMIT")
            stamp=clock()
            require(stamp.utcoffset() is not None and stamp.utcoffset().total_seconds()==0,"CAPTURE_TIME")
            rec.update(captured_at_utc=stamp.isoformat(),response_sha256=hashlib.sha256(raw).hexdigest())
            write_once(dest/(stem+".response.json"),raw)
            write_once(dest/(stem+".receipt.json"),json_bytes(rec))
            counts=inspector(raw,m,day)
            require(type(counts["ARITHMETIC_MATCH"]) is int and counts["ARITHMETIC_MATCH"]>=500,"REPAIR_IMPLAUSIBLY_SMALL")
            entry={**rec,"status":"arithmetic_match","counts":dict(counts)}
        except (OSError,ValueError,TypeError,KeyError,ArithmeticError) as exc:
            entry={**rec,"status":"blocked",**tls.error(exc)}
        entries.append(entry)
        print(f"V113D1 {len(entries)}/10 {m} {day} {entry['status']}",flush=True)
        if entry["status"]=="blocked":break
    ok=[e for e in entries if e["status"]=="arithmetic_match"]
    report={"status":"V113D1_TAIL_CAPTURE_COMPLETE" if len(ok)==10 else "V113D1_TAIL_CAPTURE_PARTIAL",
        "parent_sha256":PARENT_SHA,"planned_requests":10,"http_request_attempts":len(entries),
        "verified_market_days":len(ok),"request_interval_seconds":INTERVAL,"automatic_retries":0,
        "arithmetic_rows_by_market":{m:sum(e["counts"]["ARITHMETIC_MATCH"] for e in ok if e["market"]==m) for m in r.URLS},
        "entries":entries,"original_cache_not_written":True,"historical_publication_time_verified":False,
        "incremental_factors_recomputed":False,"approved_training_rows":0,"actual_predictions_issued":0,
        "production_neon_writes":0,"line_messages_sent":0,"orders_submitted":0,
        "trade_authorized":False,"model_release":"BLOCKED"}
    write_once(dest/"report.json",json_bytes(report))
    return report

def main():
    ap=argparse.ArgumentParser(description=__doc__)
    for name in ("root","calendar-supplement","parent","output"):
        ap.add_argument("--"+name,type=Path,required=True)
    ap.add_argument("--retrieve",action="store_true",required=True)
    x=ap.parse_args()
    root=x.root.absolute();dest=x.output.absolute()
    require(all(q.absolute().parent==root for q in (x.calendar_supplement,x.parent,dest))
        and not any(d.p._is_reparse(q) or not q.is_dir() or (q/".git").exists() for q in (root,*root.parents))
        and dest.name.startswith("v113d1-tail-institutional-") and not dest.exists() and not dest.is_symlink(),"PRIVATE_SCOPE")
    parent=d.c.b.a.pinned(x.parent.absolute(),PARENT_SHA,4*1024*1024)
    cal=list(d.c.load_frozen_calendar(root,x.calendar_supplement.absolute()))
    template=preflight(root,cal,parent)
    print("V113D1 SOURCE SCOPE PASS; MAXIMUM 10 REQUESTS",flush=True)
    report=retrieve(dest,template)
    print(json.dumps(report,ensure_ascii=False,indent=2,allow_nan=False))
    print(dest)
    if report["status"]!="V113D1_TAIL_CAPTURE_COMPLETE":raise SystemExit(2)

if __name__=="__main__":main()
