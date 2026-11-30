"""Owner-run, fixed 24-date institutional repair pilot; separate immutable evidence."""
import argparse
from collections import Counter
from datetime import datetime,timezone
import hashlib
import json
from pathlib import Path
import time
from urllib.parse import urlsplit,parse_qsl
import requests
from scripts.v51_institutional_gap_priority import run as priority,date_sets,PINS
from scripts.v51_institutional_cache_replay import read,iso
from scripts.v51_institutional_cache_inventory import decode
from scripts.v51_institutional_daily_windows import Windows
from scripts.v51_issuer_depth import load_frozen_calendar
from scripts.v51_archive_reconcile import _is_reparse

DATES=("2023-06-30","2023-11-30","2024-02-29","2024-04-30","2024-05-02",
       "2024-06-28","2024-07-31","2024-08-01","2024-10-30","2024-11-29","2024-12-02",
       "2025-02-27","2025-05-29","2025-07-31","2025-08-29","2025-11-28","2025-12-01","2025-12-31",
       "2026-02-26","2026-03-02","2026-05-29","2026-06-30","2026-07-01","2026-07-31")
BATCH_SHA="1462802371eb2f9177c3df05666aa3210f6d25770ebcf9c5d2bb03913bac4c28"
OUTPUT="v51-institutional-gap-pilot-01"
URLS={"twse":"https://www.twse.com.tw/rwd/zh/fund/T86",
      "tpex":"https://www.tpex.org.tw/www/zh-tw/insti/dailyTrade"}
MAX_BYTES=4_000_000

DATE_FORMATS=("iso","slash","compact","roc_iso","roc_slash","roc_compact")

def format_date(d,fmt):
    if fmt not in DATE_FORMATS or iso(d)!=d:
        raise ValueError("TPEX_TEMPLATE_DATE_FORMAT")
    y,mo,day=d.split("-")
    if fmt.startswith("roc_"):
        y=f"{int(y)-1911:03d}"
        fmt=fmt[4:]
    sep={"iso":"-","slash":"/","compact":""}[fmt]
    return sep.join((y,mo,day))

def tpex_template(root):
    # Use three known prior raw-envelope dates; all nondate parameters must agree.
    samples=("2022-12-02","2025-01-02","2026-11-19")
    templates=[]
    for d in samples:
        _,_,obj=read(root/"v3-tpex-institutional-official-cache"/(d+".json"),root)
        u=urlsplit(obj["url"])
        if u.scheme+"://"+u.netloc+u.path!=URLS["tpex"] or u.fragment:
            raise ValueError("TPEX_TEMPLATE_ENDPOINT")
        q=parse_qsl(u.query,keep_blank_values=True,strict_parsing=True)
        if len(dict(q))!=len(q) or len(q)>12 or "date" not in dict(q):
            raise ValueError("TPEX_TEMPLATE_PARAMS")
        params=dict(q)
        v=params.pop("date")
        if iso(v)!=d:
            raise ValueError("TPEX_TEMPLATE_DATE")
        formats=[fmt for fmt in DATE_FORMATS if format_date(d,fmt)==v]
        if len(formats)!=1:
            raise ValueError("TPEX_TEMPLATE_DATE_FORMAT")
        fmt=formats[0]
        templates.append((params,fmt))
    if any(t!=templates[0] for t in templates[1:]):
        raise ValueError("TPEX_TEMPLATE_DRIFT")
    return templates[0]

def parameters(m,d,template):
    if m=="twse":
        return {"date":d.replace("-",""),"selectType":"ALL","response":"json"}
    p,fmt=template
    return {**p,"date":format_date(d,fmt)}

def fetch(m,params):
    with requests.get(URLS[m],params=params,headers={"Accept":"application/json",
            "User-Agent":"TwStockResearch/1.0"},timeout=(10,35),stream=True,allow_redirects=False) as r:
        if r.status_code!=200:
            raise ValueError("HTTP_STATUS_"+str(r.status_code))
        buf=bytearray()
        for chunk in r.iter_content(65536):
            buf.extend(chunk)
            if len(buf)>MAX_BYTES:
                raise ValueError("RESPONSE_LIMIT")
    return bytes(buf)

def inspect(raw,m,d):
    if not isinstance(raw,bytes) or not 0<len(raw)<=MAX_BYTES:
        raise ValueError("RESPONSE_LIMIT")
    a=Windows([d])
    a.consume(m,d,decode(raw))
    c=a.report()[m]["counts"]
    valid=c.get("ARITHMETIC_MATCH",0)
    if not valid or c["raw_rows"]!=sum(c.get(k,0) for k in ("ARITHMETIC_MATCH","NON_FOUR_DIGIT_SECURITY","EXCLUDED_SECURITY")):
        raise ValueError("ROW_ARITHMETIC_OR_COVERAGE")
    return c

def pilot(root,calendar,*,fetcher=fetch,pause=time.sleep,preflight=priority,template_reader=tpex_template):
    r=preflight(root,calendar)
    if tuple(r["selected_dates"])!=DATES or r["batch_date_sha256"]!=BATCH_SHA:
        raise ValueError("PINNED_BATCH_DRIFT")
    template=template_reader(root)
    print(f"PREFLIGHT PASS: TPEx date format={template[1]}; network requests not yet started",flush=True)
    if _is_reparse(root):
        raise ValueError("ROOT_REPARSE")
    dest=root/OUTPUT
    dest.mkdir(exist_ok=False)
    attempts=0
    entries=[]
    admitted={m:set() for m in URLS}
    outcomes=Counter()
    for m in URLS:
        for d in DATES:
            if attempts:
                pause(4)
            attempts+=1
            params=parameters(m,d,template)
            rec={"market":m,"date":d,"source":URLS[m],"params":params,
                 "captured_at_utc":datetime.now(timezone.utc).isoformat(),"research_only":True}
            stem=m+"-"+d
            try:
                raw=fetcher(m,params)
                if not isinstance(raw,bytes) or not 0<len(raw)<=MAX_BYTES:
                    raise ValueError("RESPONSE_LIMIT")
                rec["response_sha256"]=hashlib.sha256(raw).hexdigest()
                with (dest/(stem+".response.json")).open("xb") as f:
                    f.write(raw)
                with (dest/(stem+".receipt.json")).open("x",encoding="utf-8") as f:
                    json.dump(rec,f,ensure_ascii=True)
                raw2=(dest/(stem+".response.json")).read_bytes()
                if hashlib.sha256(raw2).hexdigest()!=rec["response_sha256"] or json.loads((dest/(stem+".receipt.json")).read_text(encoding="utf-8"))!=rec:
                    raise ValueError("READBACK")
                c=inspect(raw2,m,d)
                entries.append({**rec,"status":"arithmetic_match","counts":c})
                admitted[m].add(d)
                outcomes["arithmetic_match"]+=1
                print(f"INSTITUTIONAL {attempts}/48 {m} {d} arithmetic_match rows={c['ARITHMETIC_MATCH']}",flush=True)
            except (ValueError,TypeError,KeyError,OSError,ArithmeticError,requests.RequestException) as e:
                entries.append({**rec,"status":"blocked","error_type":type(e).__name__,
                                "error_code":str(e) if isinstance(e,ValueError) and str(e).isupper() and len(str(e))<80 else None})
                outcomes["blocked"]+=1
                print(f"INSTITUTIONAL {attempts}/48 {m} {d} blocked {type(e).__name__}",flush=True)
                break
    if attempts!=sum(outcomes.values()) or attempts>48:
        raise ValueError("ATTEMPT_CONSERVATION")
    both=admitted["twse"]&admitted["tpex"]
    report={"status":"INSTITUTIONAL_GAP_PILOT_COMPLETE" if len(both)==24 else "INSTITUTIONAL_GAP_PILOT_PARTIAL",
            "planned_requests":48,"http_request_attempts":attempts,"outcomes":dict(outcomes),
            "admitted_dates_by_market":{m:sorted(v) for m,v in admitted.items()},
            "both_market_admitted_dates":len(both),"remaining_dates_without_both_market_repair":297-len(both),
            "admitted_arithmetic_rows_by_market":{m:sum(e["counts"]["ARITHMETIC_MATCH"] for e in entries if e["market"]==m and e["status"]=="arithmetic_match") for m in URLS},
            "original_cache_not_written":True,"strict20_windows_not_recomputed":True,
            "historical_publication_time_verified":False,"approved_training_rows":0,
            "production_neon_writes":0,"line_messages_sent":0,"model_release":"BLOCKED"}
    with (dest/"report.json").open("x",encoding="utf-8") as f:
        json.dump({**report,"entries":entries},f,indent=2,ensure_ascii=True,allow_nan=False)
    return report

if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--root",type=Path,required=True)
    p.add_argument("--calendar-supplement",type=Path,required=True)
    p.add_argument("--retrieve-pilot",action="store_true",required=True)
    a=p.parse_args()
    print(json.dumps(pilot(a.root,load_frozen_calendar(a.root,a.calendar_supplement)),indent=2,allow_nan=False))
