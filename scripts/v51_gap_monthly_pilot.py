"""Bounded free official TWSE STOCK_DAY pilot. Uses frozen gap queue only."""
import argparse
from collections import Counter
from datetime import datetime,timezone
import hashlib
import json
from pathlib import Path
import time
import requests
from scripts.v51_gap_queue import load,plan
from scripts.v51_archive_reconcile import _is_reparse
from scripts.v51_monthly_gap_review import parse_monthly

URL="https://www.twse.com.tw/rwd/zh/afterTrading/STOCK_DAY"
MAX_BYTES=2_000_000

def fetch(s,m):
    params={"response":"json","date":m.replace("-","")+"01","stockNo":s}
    with requests.get(URL,params=params,headers={"Accept":"application/json","User-Agent":"TwStockResearch/1.0"},
                      timeout=(10,30),stream=True,allow_redirects=False) as r:
        if r.status_code!=200:
            raise ValueError("HTTP_STATUS")
        data=bytearray()
        for chunk in r.iter_content(65536):
            data.extend(chunk)
            if len(data)>MAX_BYTES:
                raise ValueError("RESPONSE_LIMIT")
    return bytes(data)

def classify(raw,s,m,days):
    obj=json.loads(raw.decode("utf-8-sig"))
    if not isinstance(obj,dict):
        raise ValueError("RESPONSE_SCHEMA")
    if obj.get("stat")!="OK":
        return {d:"unverified_no_data_or_error" for d in days}
    code,month,rows=parse_monthly(obj)
    if (code,month)!=(s,m):
        raise ValueError("RESPONSE_IDENTITY")
    return {d:("no_row" if d not in rows else "invalid_ohlcv" if rows[d] is None else "valid_candidate") for d in days}

def pilot(root,fetcher=fetch,pause=time.sleep):
    root=Path(root)
    if not root.is_dir() or _is_reparse(root):
        raise ValueError("ROOT")
    queue=load(root)
    targets=plan(queue["keys"])
    dest=root/"v51-gap-monthly-pilot-01"
    # One explicit run only; no repeated downloads on accidental rerun.
    dest.mkdir(exist_ok=False)
    counts=Counter({k:0 for k in ("valid_candidate","invalid_ohlcv","no_row","unverified_no_data_or_error","blocked")})
    calls=0
    evidence=[]
    for s,m,days in targets:
        if calls:
            pause(4)
        calls+=1
        try:
            raw=fetcher(s,m)
            if not isinstance(raw,bytes) or not 0<len(raw)<=MAX_BYTES:
                raise ValueError("RESPONSE_LIMIT")
            outcome=classify(raw,s,m,days)
            h=hashlib.sha256(raw).hexdigest()
            stem=f"twse-{s}-{m}"
            with (dest/(stem+".response.json")).open("xb") as f:
                f.write(raw)
            receipt={"source_url":URL,"stock_id":s,"month":m,"sha256":h,
                     "captured_at_utc":datetime.now(timezone.utc).isoformat(),
                     "queue_sha256":queue["keys_sha256"],"research_only":True}
            with (dest/(stem+".receipt.json")).open("x",encoding="utf-8") as f:
                json.dump(receipt,f,ensure_ascii=True)
            counts.update(outcome.values())
            evidence.append({"stock_id":s,"month":m,"response_sha256":h,"outcomes":outcome})
            print(f"PILOT {calls}/{len(targets)} keys={len(days)} candidate={sum(v=='valid_candidate' for v in outcome.values())}",flush=True)
        except (ValueError,TypeError,OSError,ArithmeticError,requests.RequestException) as e:
            counts["blocked"]+=len(days)
            evidence.append({"stock_id":s,"month":m,"status":"BLOCKED","keys":len(days),"error_type":type(e).__name__})
            if isinstance(e,(requests.RequestException,OSError)) or str(e)=="HTTP_STATUS":
                break
    attempted=sum(counts.values())
    if attempted!=sum(len(ds) for _,_,ds in targets[:calls]):
        raise ValueError("PILOT_CONSERVATION")
    report={"status":"PILOT_COMPLETE" if calls==len(targets) and not counts["blocked"] else "PILOT_PARTIAL",
            "queue_sha256":queue["keys_sha256"],"planned_issuer_months":len(targets),"http_request_attempts":calls,
            "planned_gap_keys":sum(len(ds) for _,_,ds in targets),"attempted_gap_keys":attempted,
            "counts":dict(counts),"source_absence_proves_halt":False,"approved_new_rows":0,
            "approved_training_rows":0,"production_neon_writes":0,"line_messages_sent":0,"model_release":"BLOCKED"}
    with (dest/"report.json").open("x",encoding="utf-8") as f:
        json.dump({**report,"private_evidence":evidence},f,ensure_ascii=True,indent=2)
    return report

if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--root",type=Path,required=True)
    p.add_argument("--retrieve-pilot",action="store_true",required=True)
    print(json.dumps(pilot(p.parse_args().root),indent=2,allow_nan=False))
