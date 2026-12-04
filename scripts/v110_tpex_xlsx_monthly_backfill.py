"""V110L: official XLSX monthly backfill with three independent CSV pilot comparisons."""
import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import re
import shutil
import time
import requests
from scripts import v110_tpex_monthly_history_inventory as j
from scripts import v110_tpex_xlsx_reader as x
from zipfile import BadZipFile
from xml.etree.ElementTree import ParseError
from openpyxl.utils.exceptions import InvalidFileException

p=j.p
require=j.require
PARENT_SHA="ce567b35639ba199401ef974c904c4feed37d59a4451ca8a62ddbbf733f5472e"
BASE="https://www.tpex.org.tw/storage/ch/stock/statistics/idx"
USER_XLSX_EVIDENCE=BASE+"/115/IDX3_11511.xlsx"
FAILED_SHA="bed94ad5e6a400e0c193e615b078ab95811e389b8b60463bd6e4acad5adc94a9"
MAX_RAW=j.i.h.MAX_BYTES
MAX_REQUESTS=24
MAX_STORE=160*1024*1024
MIN_FREE=1024**3
PILOTS=j.i.h.MONTHS

def url(month):
    require(isinstance(month,str) and re.fullmatch(r"20[0-9]{2}-(?:0[1-9]|1[0-2])",month)
        and "2021-11"<=month<="2026-11","MONTH_SCOPE")
    y,m=map(int,month.split("-"))
    roc=y-1911
    return f"{BASE}/{roc}/IDX3_{roc}{m:02d}.xlsx"

def fetch(month):
    target=url(month)
    with requests.Session() as s:
        s.trust_env=False
        with s.get(target,headers={"User-Agent":"TwStockAI research monthly source verification",
                "Accept":"application/vnd.openxmlformats-officedocument.spreadsheetml.sheet,application/octet-stream"},
                timeout=(12,40),stream=True,allow_redirects=False,verify=True) as r:
            require(r.status_code==200,f"HTTP_{r.status_code}")
            require(r.url==target,"URL_MISMATCH")
            require(r.headers.get("Content-Type","").split(";")[0].strip().lower() in (
                "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet","application/octet-stream"),"CONTENT_TYPE")
            chunks=[];size=0
            for block in r.iter_content(chunk_size=65536):
                size+=len(block)
                require(size<=MAX_RAW,"RESPONSE_CAP")
                chunks.append(block)
            require(size>0,"EMPTY_RESPONSE")
            return b"".join(chunks)

def signature(report):
    return frozenset(z["label"] for z in report["columns"])

def review(raw,month,cal,pilots,pilot_raw):
    try:
        z=x.workbook_table(raw,month,cal)
        compared=0
        if month in pilots:
            compared=x.compare_pilot(z,pilot_raw[month],month,cal)
            status="PILOT_SOURCE_MATCHED"
        else:
            old=signature(pilots["2021-11"]);new=signature(pilots["2023-07"])
            reduced=old-{"線上遊戲業指數","線上遊戲業報酬指數"}
            allowed={old,reduced} if month<"2023-07" else {new}
            require(frozenset(z["bases"]) in allowed,"NEW_SCHEMA_REVIEW")
            known={label:{x.base_date(q["base"]) for a in pilots.values() for q in a["columns"]
                   if q["label"]==label} for label in z["bases"]}
            require(all(b in known[label] for label,b in z["bases"].items()),"INDEX_BASE_REVIEW")
            status="MONTH_SOURCE_CANDIDATE"
        return {"status":status,"matched_dates":z["matched_dates"],
            "monthly_date_rows":z["monthly_date_rows"],"price_columns":z["price_columns"],
            "total_return_columns":z["total_return_columns"],"source_sha256":p.sha(raw),
            "compared_pilot_cells":compared,"panels":z["panels"],
            "schema_labels":sorted(z["bases"]),"index_bases":z["bases"]}
    except (ValueError,BadZipFile,InvalidFileException,ParseError,OverflowError) as exc:
        return {"status":"SOURCE_REVIEW","matched_dates":0,"reason":str(exc),
            "source_sha256":p.sha(raw)}

def read_job(folder,month,cal,pilots,pilot_raw):
    require(folder.is_dir() and not p._is_reparse(folder)
        and {f.name for f in folder.iterdir()}=={"source.xlsx","receipt.json"},"INCOMPLETE_JOB")
    for file in folder.iterdir():
        require(file.is_file() and not p._is_reparse(file),"JOB_FILE_SCOPE")
    raw=p.read_bounded(folder/"source.xlsx",MAX_RAW)
    rec=j.i.decode(p.read_bounded(folder/"receipt.json",65536))
    require(set(rec)=={"month","url","bytes","sha256","captured_at_utc"}
        and rec["month"]==month and rec["url"]==url(month)
        and rec["bytes"]==len(raw) and rec["sha256"]==p.sha(raw),"RECEIPT_PARITY")
    require(datetime.fromisoformat(rec["captured_at_utc"]).utcoffset().total_seconds()==0,"UTC")
    return {**rec,**review(raw,month,cal,pilots,pilot_raw)}

def save_job(folder,month,raw,cal,pilots,pilot_raw):
    require(isinstance(raw,bytes) and 0<len(raw)<=MAX_RAW,"RESPONSE_CAP")
    folder.mkdir(exist_ok=False)
    with (folder/"source.xlsx").open("xb") as f:f.write(raw)
    p.write_json(folder/"receipt.json",{"month":month,"url":url(month),"bytes":len(raw),
        "sha256":p.sha(raw),"captured_at_utc":datetime.now(timezone.utc).isoformat()})
    return read_job(folder,month,cal,pilots,pilot_raw)

def batch(store,cal,pilots,pilot_raw,limit,*,fetcher=fetch,pause=time.sleep,disk_usage=shutil.disk_usage):
    require(type(limit) is int and 0<=limit<=MAX_REQUESTS,"REQUEST_LIMIT")
    require(store.is_dir() and not p._is_reparse(store),"STORE_SCOPE")
    months=j.plan(cal)
    require(set(pilots)==set(pilot_raw)==set(PILOTS) and set(PILOTS)<=set(months),"PILOT_SCOPE")
    jobs={};size=0
    for folder in sorted(store.iterdir()):
        month=folder.name
        require(month in months,"UNEXPECTED_JOB")
        jobs[month]=read_job(folder,month,cal,pilots,pilot_raw)
        size+=sum(f.stat().st_size for f in folder.iterdir())
        require(size<=MAX_STORE,"STORE_CAP")
    attempts=0
    stop=next(("SOURCE_REVIEW:"+m for m,z in sorted(jobs.items()) if z["status"]=="SOURCE_REVIEW"),None)
    order=list(PILOTS)+[m for m in months if m not in PILOTS]
    for month in order:
        if stop or attempts>=limit:break
        if month in jobs:continue
        require(month in PILOTS or all(jobs.get(m,{}).get("status")=="PILOT_SOURCE_MATCHED" for m in PILOTS),
            "PILOT_REQUIRED")
        if size+MAX_RAW+65536>MAX_STORE or disk_usage(store).free<MIN_FREE+MAX_RAW:
            stop="CAPACITY_LIMIT";break
        if attempts:pause(5)
        attempts+=1
        try:raw=fetcher(month)
        except (ValueError,OSError,requests.RequestException) as exc:
            stop=f"FETCH_REVIEW:{month}:{str(exc)[:180]}";break
        z=save_job(store/month,month,raw,cal,pilots,pilot_raw)
        jobs[month]=z;size+=sum(f.stat().st_size for f in (store/month).iterdir())
        print("V110L",len(jobs),"/",len(months),month,z["status"],z["matched_dates"],flush=True)
        if z["status"]=="SOURCE_REVIEW":stop="SOURCE_REVIEW:"+month
    verified=[m for m in PILOTS if jobs.get(m,{}).get("status")=="PILOT_SOURCE_MATCHED"]
    good={m:z for m,z in jobs.items() if z["status"]=="MONTH_SOURCE_CANDIDATE"}
    # The manually obtained pilots remain research candidates even if the new endpoint is not verified.
    dates=sum(z["matched_dates"] for z in pilots.values())+sum(z["matched_dates"] for z in good.values())
    missing=[m for m in months if m not in pilots and m not in good]
    return {"status":"V110L_HISTORY_CANDIDATE_COMPLETE" if not missing and len(verified)==3 and not stop
            else "V110L_SOURCE_REVIEW" if stop else "V110L_BATCH_COMPLETE",
        "reference_months":len(months),"reference_sessions":len(cal),
        "pilot_source_matched_months":len(verified),"pilot_source_matched":verified,
        "endpoint_pilot_verified":len(verified)==3,"http_request_attempts":attempts,
        "saved_source_jobs":len(jobs),"candidate_complete_months":len(pilots)+len(good),
        "candidate_complete_dates":dates,"missing_months":missing,"cache_bytes":size,
        "stop_reason":stop,"jobs":[jobs[m] for m in sorted(jobs)],
        "source_origin_authenticated":False,"historical_availability_verified":False,
        "historical_sector_membership_verified":False,"tpex_sector_history_verified":False,
        "sector_price_rows_admitted":0,"sector_total_return_rows_admitted":0,
        "approved_training_rows":0,"approved_total_return_rows":0,"model_fit_runs":0,
        "production_neon_writes":0,"line_messages_sent":0,"trade_authorized":False,"model_release":"BLOCKED"}

def run(root,archive,inputs,parent,pilot,inventory,failed,store,limit):
    root,archive,inputs,parent,pilot,inventory,failed,store=map(lambda x:Path(x).absolute(),
        (root,archive,inputs,parent,pilot,inventory,failed,store))
    require(root==inventory.parent==store.parent and store!=inputs and store.name=="v110l-tpex-xlsx-cache"
        and failed.parent==root and not p._is_reparse(failed)
        and not p._is_reparse(inventory),"PRIVATE_SCOPE")
    failed_raw=p.read_bounded(failed,1024*1024)
    require(p.sha(failed_raw)==FAILED_SHA,"V110K_FAILED_SHA")
    f=j.i.decode(failed_raw)
    require(f["status"]=="V110K_SOURCE_REVIEW" and f["inventory_sha256"]==PARENT_SHA
        and f["http_request_attempts"]==1 and f["saved_source_jobs"]==0
        and f["stop_reason"]=="FETCH_REVIEW:2021-11:HTTP_302"
        and f["candidate_complete_dates"]==46 and f["model_release"]=="BLOCKED","V110K_FAILED_GATE")
    raw=p.read_bounded(inventory,16*1024*1024)
    require(p.sha(raw)==PARENT_SHA,"V110J_PARENT_SHA")
    prior=j.i.decode(raw)
    require(prior["status"]=="V110J_MONTH_INVENTORY_COMPLETE" and prior["candidate_complete_months"]==3
        and prior["candidate_complete_dates"]==46 and len(prior["missing_months"])==58
        and prior["model_release"]=="BLOCKED","V110J_GATE")
    require(json.loads(json.dumps(j.run(root,archive,inputs,parent,pilot),ensure_ascii=False))==prior,"V110J_REPLAY_PARITY")
    r=j.i.decode(p.read_bounded(pilot,8*1024*1024))
    cal=sorted({z["date"] for z in j.i.h.g.gate(archive)["rows"]})
    pilots={z["month"]:z for z in r["reports"]}
    pilot_raw={m:p.read_bounded(inputs/(m+".csv"),MAX_RAW) for m in PILOTS}
    for m in PILOTS:require(p.sha(pilot_raw[m])==pilots[m]["sha256"],"PILOT_BYTES")
    store.mkdir(exist_ok=True)
    return {"inventory_sha256":PARENT_SHA,"user_xlsx_link_evidence":USER_XLSX_EVIDENCE,
        "previous_failed_report_sha256":FAILED_SHA,
        "xlsx_url_template":BASE+"/{roc}/IDX3_{roc}{month}.xlsx",
        **batch(store,cal,pilots,pilot_raw,limit)}

def main():
    ap=argparse.ArgumentParser(description=__doc__)
    for n in ("root","archive","inputs","parent","pilot","inventory","failed","store","output"):
        ap.add_argument("--"+n,type=Path,required=True)
    ap.add_argument("--limit",type=int,default=3)
    x=ap.parse_args()
    require(x.output.absolute().parent==x.root.absolute() and x.output.suffix==".json"
        and not x.output.exists() and not x.output.is_symlink(),"OUTPUT_SCOPE")
    r=run(x.root,x.archive,x.inputs,x.parent,x.pilot,x.inventory,x.failed,x.store,x.limit)
    p.write_json(x.output,r)
    print(json.dumps({**r,"jobs":len(r["jobs"])},ensure_ascii=False,indent=2,allow_nan=False));print(x.output)

if __name__=="__main__":main()
