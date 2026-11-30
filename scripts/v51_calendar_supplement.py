"""Retrieve only the 13 known missing/stale FMTQIK months; no overwrite."""
import argparse
from datetime import datetime,timezone
import hashlib
import json
from pathlib import Path
import tempfile
import time
import requests
from scripts.v51_calendar_reference_audit import audit,parse_month,MAX_FILE_BYTES
from scripts.v51_archive_reconcile import _is_reparse

URL="https://www.twse.com.tw/exchangeReport/FMTQIK"
TARGETS=("2021-11","2021-12",*(f"2022-{m:02d}" for m in range(1,11)),"2026-11")
def fetch_month(month):
    if month not in TARGETS:
        raise ValueError("MONTH_NOT_AUTHORIZED")
    params={"date":month.replace("-","")+"01","response":"json"}
    with requests.get(URL,params=params,timeout=(10,30),stream=True,allow_redirects=False,
                      headers={"Accept":"application/json","User-Agent":"TwStockResearchCalendar/1.0"}) as response:
        if response.status_code!=200:
            raise ValueError("HTTP_STATUS")
        data=bytearray()
        for chunk in response.iter_content(65536):
            data.extend(chunk)
            if len(data)>MAX_FILE_BYTES:
                raise ValueError("RESPONSE_LIMIT")
    raw=bytes(data)
    receipt={"sha256":hashlib.sha256(raw).hexdigest(),"source_url":URL,"params":params,
             "captured_at_utc":datetime.now(timezone.utc).isoformat(),"research_only":True}
    parse_month(raw,receipt,month)
    return raw,receipt

def supplement(root,fetch=fetch_month,pause=time.sleep,compare=audit):
    root=Path(root)
    if not root.is_dir() or _is_reparse(root):
        raise ValueError("PRIVATE_ROOT_UNAVAILABLE")
    dest=Path(tempfile.mkdtemp(prefix="v51-calendar-supplement-",dir=root))
    calls=0
    saved=[]
    errors={}
    for month in TARGETS:
        if calls:
            pause(4)
        calls+=1
        try:
            raw,receipt=fetch(month)
            dates=parse_month(raw,receipt,month)
            with (dest/f"twse-fmtqik-{month}.response.json").open("xb") as f:
                f.write(raw)
            with (dest/f"twse-fmtqik-{month}.receipt.json").open("x",encoding="utf-8") as f:
                json.dump(receipt,f,ensure_ascii=True,indent=2)
            saved.append(month)
            print(f"CALENDAR {month} SAVED dates={len(dates)}",flush=True)
        except (ValueError,OSError,TypeError,KeyError,AttributeError,requests.RequestException) as e:
            errors[month]=type(e).__name__
            print(f"CALENDAR {month} BLOCKED {type(e).__name__}",flush=True)
            if isinstance(e,requests.RequestException) or str(e)=="HTTP_STATUS":
                break
    result=compare(root,supplemental=dest)
    return {"status":"SUPPLEMENT_DIAGNOSTIC_COMPLETE" if len(saved)==len(TARGETS) and not errors else "SUPPLEMENT_PARTIAL",
            "supplemental_directory":dest.name,"target_months":len(TARGETS),"http_request_attempts":calls,
            "saved_months":saved,"retrieval_errors":errors,"calendar_audit":result,
            "original_cache_overwrites":0,"approved_training_rows":0,"production_neon_writes":0,
            "line_messages_sent":0,"model_release":"BLOCKED"}

if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--root",required=True,type=Path)
    p.add_argument("--retrieve-13-months",required=True,action="store_true")
    args=p.parse_args()
    print("=== V51 BOUNDED CALENDAR SUPPLEMENT ===")
    print(json.dumps(supplement(args.root),indent=2,allow_nan=False))
