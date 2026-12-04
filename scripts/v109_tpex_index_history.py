"""Bounded resumable TPEx monthly index source review; no model admission."""
import argparse
from collections import Counter
from datetime import datetime,timezone
import json
from pathlib import Path
import re
import shutil
import time
import requests
from scripts import v109_taiex_breadth_integration as c

p=c.p
require=p.require
decode=c.b.a.e.d.c.decode
PARENT_SHA="c937b5aac2219a303c2b7bfdc25ce07e93f9a88f0a8a39ebfb439735b47ec47d"
URL="https://www.tpex.org.tw/www/zh-tw/indexInfo/inx"
MONTHS=tuple(c.c.months())
PILOT=("2021-11","2024-06","2026-11")
PLAN=PILOT+tuple(m for m in MONTHS if m not in PILOT)
MAX_REQUESTS=12
MAX_RAW=1024**2
MAX_STORE=128*1024**2
MIN_FREE=1024**3
STORE="v109d-tpex-index-cache"

def gate(path):
    raw=p.read_bounded(path,c.MAX)
    require(p.sha(raw)==PARENT_SHA,"V109C_PARENT_SHA")
    r=decode(raw)
    require(r["status"]=="V109C_TAIEX_BREADTH_RESEARCH_COMPLETE"
        and r["parent_report_sha256"]==c.PARENT_SHA and r["snapshot_sha256"]==c.b.a.e.SNAPSHOT_HASH
        and r["calendar_sha256"]==c.b.a.e.d.a.h.g.f.EXPECTED_HASH
        and r["reference_sessions"]==r["taiex_sessions"]==1216 and len(r["rows"])==1216
        and r["tpex_index_sessions"]==0 and r["source_months"]==61 and r["local_source_receipts"]==62
        and r["approved_training_rows"]==r["approved_total_return_rows"]==r["model_fit_runs"]==r["http_requests"]==0
        and r["production_neon_writes"]==r["line_messages_sent"]==0 and r["model_release"]=="BLOCKED","PARENT_GATE")
    return r

def params(month):
    require(month in MONTHS,"MONTH_SCOPE")
    return {"date":month.replace("-","/")+"/01","response":"json"}

def fetch(month):
    with requests.get(URL,params=params(month),headers={"Accept":"application/json","User-Agent":"TwStockResearch/1.0"},
        timeout=(15,45),allow_redirects=False,stream=True) as r:
        require(r.status_code==200,"HTTP_STATUS")
        data=bytearray()
        for chunk in r.iter_content(65536):
            data.extend(chunk);require(len(data)<=MAX_RAW,"RESPONSE_CAP")
    require(bool(data),"EMPTY_BODY")
    return bytes(data)

def day_value(value):
    require(isinstance(value,str),"DATE_TYPE")
    return c.c.date_value(value.strip()).isoformat()

def number(value):
    require(isinstance(value,(str,int,float)) and not isinstance(value,bool),"NUMBER_TYPE")
    return c.numeric(str(value))

def parse(raw,month,expected):
    obj=decode(raw)
    require(isinstance(obj,dict) and obj.get("stat") in ("ok","OK"),"SOURCE_STATUS")
    tables=obj.get("tables",[obj])
    require(isinstance(tables,list) and len(tables)==1 and isinstance(tables[0],dict),"TABLE")
    table=tables[0];fields=table.get("fields");rows=table.get("data")
    require(isinstance(fields,list) and all(isinstance(x,str) and x.strip() for x in fields)
        and len(set(fields))==len(fields) and isinstance(rows,list) and 1<=len(rows)<=31,"SCHEMA")
    dates=[k for k in ("日期","交易日期") if k in fields]
    observed_schema=["日期","開市","最高","最低","收市","漲/跌"]
    # The newly observed alias is valid only in the actual monthly OTC index table.
    if "收市" in fields:
        require(fields==observed_schema and table.get("title")=="櫃買指數(月查詢)","OBSERVED_INDEX_SCHEMA")
    closes=[k for k in ("收盤指數","收市指數","收盤","收盤價","收市") if k in fields]
    require(len(dates)==len(closes)==1,"INDEX_FIELDS")
    out={};boundary=[]
    for row in rows:
        require(isinstance(row,list) and len(row)==len(fields),"ROW_WIDTH")
        x=dict(zip(fields,row));day=day_value(x[dates[0]])
        require(day[:7]==month and day not in out,"MONTH_OR_DUPLICATE")
        require(datetime.fromisoformat(day).weekday()<5,"WEEKEND")
        price=number(x[closes[0]]);require(price>0,"INDEX_VALUE")
        if fields==observed_schema:
            o,h,l=(number(x[k]) for k in ("開市","最高","最低"))
            require(0<l<=min(o,price)<=max(o,price)<=h,"INDEX_OHLC")
        out[day]=format(price,"f")
    scoped={k:v for k,v in out.items() if "2021-11-23"<=k<="2026-11-27"}
    require(set(scoped)==set(expected),"REFERENCE_DATE_MISMATCH")
    boundary=sorted(set(out)-set(scoped))
    return {"status":"REFERENCE_MATCHED","fields":fields,"source_rows":len(rows),
        "reference_rows":len(scoped),"outside_frozen_interval_dates":boundary,
        "date_field":dates[0],"close_field":closes[0],"closes":dict(sorted(scoped.items()))}

def profile(raw,month,expected):
    try:return parse(raw,month,expected)
    except (ValueError,KeyError,TypeError,ArithmeticError) as ex:
        diag={"status":"SOURCE_REVIEW","error_type":type(ex).__name__,
            "error_code":str(ex) if re.fullmatch(r"[A-Z_]{1,80}",str(ex)) else "REVIEW_REQUIRED"}
        try:
            obj=decode(raw)
            if isinstance(obj,dict):
                diag["source_stat"]=obj.get("stat")
                diag["top_keys"]=sorted(obj)
                tables=obj.get("tables",[obj])
                if isinstance(tables,list):
                    diag["observed_tables"]=[{"fields":x.get("fields"),"title":x.get("title"),
                        "first_row":x["data"][0] if isinstance(x.get("data"),list) and x["data"] else None,
                        "last_row":x["data"][-1] if isinstance(x.get("data"),list) and x["data"] else None,
                        "source_rows":len(x["data"]) if isinstance(x.get("data"),list) else None}
                        for x in tables[:5] if isinstance(x,dict)]
        except (ValueError,KeyError,TypeError):pass
        return diag

def read_job(folder,month,expected):
    require(folder.is_dir() and not p._is_reparse(folder) and
        {x.name for x in folder.iterdir()}=={"source.raw","receipt.json"},"INCOMPLETE_JOB_REVIEW")
    receipt=decode(p.read_bounded(folder/"receipt.json",65536))
    raw=p.read_bounded(folder/"source.raw",MAX_RAW)
    require(receipt["month"]==month and receipt["source"]==URL and receipt["params"]==params(month)
        and receipt["bytes"]==len(raw) and receipt["sha256"]==p.sha(raw),"RECEIPT_PARITY")
    require(datetime.fromisoformat(receipt["captured_at_utc"]).utcoffset().total_seconds()==0,"UTC")
    return profile(raw,month,expected)

def save_job(folder,month,raw,expected):
    require(isinstance(raw,bytes) and 0<len(raw)<=MAX_RAW,"RESPONSE_CAP")
    folder.mkdir(exist_ok=False)
    with (folder/"source.raw").open("xb") as f:f.write(raw)
    p.write_json(folder/"receipt.json",{"month":month,"source":URL,"params":params(month),
        "captured_at_utc":datetime.now(timezone.utc).isoformat(),"bytes":len(raw),"sha256":p.sha(raw)})
    return read_job(folder,month,expected)

def batch(store,cal,limit,*,fetcher=fetch,pause=time.sleep,disk_usage=shutil.disk_usage):
    require(type(limit) is int and 0<=limit<=MAX_REQUESTS,"REQUEST_BUDGET")
    require(store.is_dir() and not p._is_reparse(store),"CACHE_SCOPE")
    expected={m:{d for d in cal if d[:7]==m} for m in MONTHS}
    results={};size=0
    for folder in sorted(store.iterdir()):
        m=folder.name;require(m in expected,"UNEXPECTED_CACHE_JOB")
        results[m]=read_job(folder,m,expected[m]);size+=sum(f.stat().st_size for f in folder.iterdir())
        require(size<=MAX_STORE,"CACHE_CAP")
    before=len(results);attempts=0
    stop=next(("SOURCE_REVIEW:"+m for m,x in sorted(results.items()) if x["status"]!="REFERENCE_MATCHED"),None)
    for m in PLAN:
        if stop or attempts>=limit:break
        if m in results:continue
        if size+MAX_RAW+65536>MAX_STORE or disk_usage(store).free<MIN_FREE+MAX_RAW+65536:
            stop="CAPACITY_LIMIT";break
        if attempts:pause(5)
        attempts+=1
        try:raw=fetcher(m)
        except (ValueError,OSError,requests.RequestException) as ex:
            stop="TRANSPORT_"+type(ex).__name__;break
        x=save_job(store/m,m,raw,expected[m]);results[m]=x
        size+=sum(f.stat().st_size for f in (store/m).iterdir())
        print("V109D",len(results),"/61",m,x["status"],x.get("reference_rows",0),flush=True)
        if x["status"]!="REFERENCE_MATCHED":stop="SOURCE_REVIEW:"+m;break
    matched={m:x for m,x in results.items() if x["status"]=="REFERENCE_MATCHED"}
    dates={d for x in matched.values() for d in x["closes"]}
    require(len(dates)==sum(x["reference_rows"] for x in matched.values()) and dates<=set(cal),"DATE_CONSERVATION")
    complete=len(matched)==len(MONTHS) and dates==set(cal)
    return {"status":"V109D_SOURCE_REVIEW" if stop else "V109D_HISTORY_COMPLETE" if complete else "V109D_BATCH_COMPLETE",
        "planned_months":len(MONTHS),"previous_saved_months":before,"new_saved_months":len(results)-before,
        "saved_months":len(results),"matched_months":len(matched),"remaining_months":len(MONTHS)-len(matched),
        "reference_sessions":len(cal),"matched_reference_sessions":len(dates),"http_request_attempts":attempts,
        "cache_bytes":size,"stop_reason":stop,"status_counts":dict(Counter(x["status"] for x in results.values())),
        "profiles":{m:{k:v for k,v in x.items() if k!="closes"} for m,x in sorted(results.items())},
        "closes":dict(sorted((d,v) for x in matched.values() for d,v in x["closes"].items()))}

def run(root,parent,supplement,limit):
    root,parent,supplement=map(lambda x:Path(x).absolute(),(root,parent,supplement))
    require(root==parent.parent==supplement.parent and not any(p._is_reparse(x) or not x.is_dir() or (x/".git").exists()
        for x in (root,supplement,*root.parents)),"PRIVATE_SCOPE")
    r=gate(parent);cal,src=c.b.a.e.d.a.h.g.f.resolve_calendar(root,supplement)
    require(len(cal)==1216 and [x["date"] for x in r["rows"]]==cal,"CALENDAR_PARITY")
    store=root/STORE
    if not store.exists():store.mkdir(exist_ok=False)
    require(store.is_dir() and not p._is_reparse(store),"CACHE_SCOPE")
    lock=root/(STORE+".lock")
    with lock.open("xb") as f:f.write(b"V109D single writer\n")
    try:report=batch(store,cal,limit)
    finally:lock.unlink()
    return {**report,"parent_report_sha256":PARENT_SHA,"calendar_sha256":r["calendar_sha256"],
        "source":URL,"calendar_supplement_directory":src,"tpex_price_index_candidate_only":True,
        "twse_reference_not_independent_tpex_calendar":True,"historical_availability_verified":False,
        "independent_index_crosscheck":False,"approved_training_rows":0,"approved_total_return_rows":0,
        "model_fit_runs":0,"production_neon_writes":0,"line_messages_sent":0,"trade_authorized":False,"model_release":"BLOCKED"}

def main():
    ap=argparse.ArgumentParser(description=__doc__)
    for n in ("root","parent","supplement","output"):ap.add_argument("--"+n,type=Path,required=True)
    ap.add_argument("--limit",type=int,default=12);ap.add_argument("--retrieve",action="store_true",required=True)
    x=ap.parse_args()
    require(x.output.absolute().parent==x.root.absolute() and x.output.suffix==".json"
        and not x.output.exists() and not x.output.is_symlink(),"OUTPUT_SCOPE")
    r=run(x.root,x.parent,x.supplement,x.limit)
    p.write_json(x.output,r)
    print(json.dumps({**r,"closes":len(r["closes"])},ensure_ascii=False,indent=2,allow_nan=False))
    print(x.output)
if __name__=="__main__":main()
