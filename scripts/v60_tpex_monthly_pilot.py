"""Bounded TPEx monthly evidence pilot; preserve source units and fail closed."""
import argparse
from collections import Counter,defaultdict
from datetime import datetime,timezone
from decimal import Decimal
import hashlib
import json
from pathlib import Path
import re
import time
import requests
from scripts.v51_continuation_seed import _is_reparse,read_bounded
from scripts.v51_issuer_3416_cash_capture import write_json
from scripts.v51_issuer_depth import load_frozen_calendar
from scripts.v60_validation_gap_plan import collect
from scripts.v60_validation_monthly_pilot import PARENT_SHA
from src.official_market_feed import numeric,nonnegative_int,official_date

URL="https://www.tpex.org.tw/www/zh-tw/afterTrading/tradingStock"
MAX_BYTES=2_000_000
BATCH=8
FOLDER="v60-validation-tpex-monthly-pilot-01"
PARTIAL_BODY_SHA="579d7aabd2d9c8f3491f1885123e54531aa2b7718d2cc988b3f009c626a5984c"
VOLUMES={"成交仟股","成交千股","成交張數","成交股數"}
AMOUNTS={"成交仟元","成交千元","成交金額","成交金額(元)"}
def targets(groups,refs,edges):
    out=defaultdict(set)
    for (m,d),codes in groups.items():
        if m=="tpex":
            for s in codes:
                out[s,d[:7]].add(d)
    jobs=[{"stock_id":s,"month":m,"dates":sorted(ds),
           "edge_keys":sum(("tpex",s,d) in edges for d in ds),
           "affected_labels":len(set().union(*(refs["tpex",s,d] for d in ds)))}
          for (s,m),ds in out.items()]
    return sorted(jobs,key=lambda j:(-j["edge_keys"],-len(j["dates"]),-j["affected_labels"],j["stock_id"],j["month"]))

def params(j):
    s,m=j["stock_id"],j["month"]
    if not re.fullmatch(r"[1-9][0-9]{3}",s) or s in ("1589","1808") or not re.fullmatch(r"2025-(0[1-9]|1[0-2])",m):
        raise ValueError("TPEX_MONTH_SCOPE")
    return {"response":"json","date":m.replace("-","/")+"/01","code":s}

def fetch(j):
    with requests.get(URL,params=params(j),headers={"Accept":"application/json","User-Agent":"TwStockResearch/1.0"},
                      timeout=(10,35),stream=True,allow_redirects=False) as r:
        if r.status_code!=200:
            raise ValueError("TPEX_HTTP_"+str(r.status_code))
        buf=bytearray()
        for chunk in r.iter_content(65536):
            buf.extend(chunk)
            if len(buf)>MAX_BYTES:
                raise ValueError("TPEX_MONTH_LIMIT")
    return bytes(buf)

def inspect(raw,j):
    params(j)
    if not isinstance(raw,bytes) or not 0<len(raw)<=MAX_BYTES:
        raise ValueError("TPEX_MONTH_LIMIT")
    obj=json.loads(raw.decode("utf-8-sig"))
    if not isinstance(obj,dict) or obj.get("stat")!="ok":
        raise ValueError("TPEX_MONTH_STATUS")
    tables=obj.get("tables")
    if not isinstance(tables,list) or len(tables)!=1 or not isinstance(tables[0],dict):
        raise ValueError("TPEX_MONTH_TABLES")
    t=tables[0]
    title=t.get("title")
    if not isinstance(title,str):
        raise ValueError("TPEX_MONTH_TITLE")
    year,month=j["month"].split("-")
    roc_month=f"{int(year)-1911}年{month}月"
    query_date=year+month+"01"
    current=title=="個股日成交資訊"
    if current:
        name=obj.get("name")
        if (not isinstance(name,str) or not name or name.strip()!=name
            or obj.get("code")!=j["stock_id"]
            or t.get("subtitle")!=f'{j["stock_id"]} {name} {roc_month}'
            or obj.get("date")!=query_date or t.get("date")!=query_date):
            raise ValueError("TPEX_MONTH_TITLE_IDENTITY")
    elif title!=f'{roc_month} {j["stock_id"]} 個股日成交資訊' or "subtitle" in t:
        raise ValueError("TPEX_MONTH_TITLE_IDENTITY")
    for source in (obj,t):
        if ("code" in source and source["code"]!=j["stock_id"]
            or "date" in source and source["date"]!=query_date):
            raise ValueError("TPEX_MONTH_CODE_CONFLICT")
    fields=t.get("fields")
    if not isinstance(fields,list) or any(not isinstance(x,str) for x in fields):
        raise ValueError("TPEX_MONTH_FIELDS")
    f=[re.sub(r"\s+","",x) for x in fields]
    if (len(f)!=9 or len(set(f))!=9 or f[0]!="日期" or f[1] not in VOLUMES or f[2] not in AMOUNTS
        or tuple(f[3:7]) not in (("開盤","最高","最低","收盤"),("開盤價","最高價","最低價","收盤價"))
        or f[7] not in ("漲跌","漲跌價差") or f[8] not in ("筆數","成交筆數")):
        raise ValueError("TPEX_MONTH_FIELDS")
    rows=t.get("data")
    if not isinstance(rows,list) or len(rows)>31 or (not current and not rows):
        raise ValueError("TPEX_MONTH_ROWS")
    if current or "totalCount" in t:
        count=t.get("totalCount")
        if type(count) is not int or count!=len(rows):
            raise ValueError("TPEX_MONTH_ROWS")
    by={}
    for row in rows:
        if not isinstance(row,list) or len(row)!=9:
            raise ValueError("TPEX_MONTH_ROW")
        d=official_date(re.sub(r"[*＊]+$","",str(row[0]).strip()).strip()).isoformat()
        if d[:7]!=j["month"] or d in by:
            raise ValueError("TPEX_MONTH_DATE_OR_DUPLICATE")
        try:
            o,h,l,c=map(numeric,row[3:7])
            v=nonnegative_int(row[1])
            valid=all(x is not None and x>0 for x in (o,h,l,c)) and l<=min(o,c)<=max(o,c)<=h and v is not None and v>0
        except (ValueError,TypeError,ArithmeticError):
            valid=False
        by[d]={"status":"POSITIVE_VOLUME_PRICE_CANDIDATE" if valid else "UNPRICED_OR_ZERO_VOLUME",
               "raw_row":row}
    return {"title":title,"subtitle":t.get("subtitle"),"fields":fields,"reported_volume_unit_field":f[1],
            "table_row_count":len(rows),"outcomes":{d:by.get(d,{"status":"NO_ROW"}) for d in j["dates"]}}

def replay_partial(root,job):
    if (job["stock_id"],job["month"])!=("5481","2025-06"):
        raise ValueError("TPEX_MONTH_REPLAY_JOB")
    folder=root/FOLDER
    body=folder/"tpex-5481-2025-06.response.json"
    proof=folder/"tpex-5481-2025-06.receipt.json"
    if _is_reparse(folder) or not folder.is_dir() or any(
        _is_reparse(path) or not path.is_file() for path in (body,proof)
    ):
        raise ValueError("TPEX_MONTH_REPLAY_PATH")
    raw=read_bounded(body,MAX_BYTES)
    receipt=json.loads(read_bounded(proof,4096))
    if (not isinstance(receipt,dict) or hashlib.sha256(raw).hexdigest()!=PARTIAL_BODY_SHA
        or receipt.get("raw_sha256")!=PARTIAL_BODY_SHA or receipt.get("size")!=len(raw)
        or receipt.get("source")!=URL or receipt.get("params")!=params(job)
        or receipt.get("parent_report_sha256")!=PARENT_SHA):
        raise ValueError("TPEX_MONTH_REPLAY_RECEIPT")
    inspect(raw,job)
    return raw,receipt

def capture(dest,jobs,*,fetcher=fetch,pause=time.sleep,replay=None):
    if not 1<=len(jobs)<=BATCH or len({(j["stock_id"],j["month"]) for j in jobs})!=len(jobs):
        raise ValueError("TPEX_MONTH_BATCH")
    evidence=[];counts=Counter()
    attempts=0
    for index,j in enumerate(jobs):
        name=f'tpex-{j["stock_id"]}-{j["month"]}'
        try:
            reused=index==0 and replay is not None
            if reused:
                raw,receipt=replay
            else:
                if attempts:
                    pause(5)
                attempts+=1
                raw=fetcher(j)
            if not isinstance(raw,bytes) or not 0<len(raw)<=MAX_BYTES:
                raise ValueError("TPEX_MONTH_LIMIT")
            if not reused:
                receipt={"source":URL,"params":params(j),"raw_sha256":hashlib.sha256(raw).hexdigest(),
                         "size":len(raw),"captured_at_utc":datetime.now(timezone.utc).isoformat(),"parent_report_sha256":PARENT_SHA}
            path=dest/(name+".response.json")
            with path.open("xb") as out:
                out.write(raw)
            write_json(dest/(name+".receipt.json"),receipt)
            if read_bounded(path,MAX_BYTES)!=raw:
                raise ValueError("TPEX_MONTH_READBACK")
            r=inspect(raw,j)
            evidence.append({**j,"receipt":receipt,"replayed_partial":reused,**r})
            counts.update(v["status"] for v in r["outcomes"].values())
        except (ValueError,TypeError,ArithmeticError,OSError,requests.RequestException) as e:
            evidence.append({**j,"status":"BLOCKED","error_type":type(e).__name__,
                             "reason":str(e) if isinstance(e,ValueError) and str(e).startswith("TPEX_") else None})
            counts["BLOCKED"]+=len(j["dates"])
            break
        print(f"TPEX MONTHLY {len(evidence)}/{len(jobs)}",flush=True)
    if sum(counts.values())!=sum(len(j["dates"]) for j in jobs[:len(evidence)]):
        raise ValueError("TPEX_MONTH_CONSERVATION")
    return {"status":"V60_TPEX_MONTHLY_PILOT_COMPLETE" if len(evidence)==len(jobs) and not counts["BLOCKED"] else "V60_TPEX_MONTHLY_PILOT_PARTIAL",
            "http_request_attempts":attempts,"outcome_counts":dict(counts),"evidence":evidence}

def run(root,calendar,retrieve=False,*,resume_batch=None):
    source=root/"v60-validation-label-audit-20261202.json"
    if any(_is_reparse(p) or not p.is_dir() for p in (root,*root.parents)) or _is_reparse(source) or not source.is_file():
        raise ValueError("TPEX_MONTH_ROOT")
    raw=read_bounded(source,2*1024*1024)
    if hashlib.sha256(raw).hexdigest()!=PARENT_SHA:
        raise ValueError("TPEX_MONTH_PARENT_PIN")
    groups,refs,edges=collect(json.loads(raw),calendar)
    jobs=targets(groups,refs,edges)
    if len(refs)!=137 or sum(len(j["dates"]) for j in jobs)!=44 or len(jobs)>44:
        raise ValueError("TPEX_MONTH_SCOPE_COUNTS")
    if resume_batch is not None and not 1<=resume_batch<=(len(jobs)+BATCH-1)//BATCH:
        raise ValueError("TPEX_MONTH_RESUME_BATCH")
    offset=0 if resume_batch is None else (resume_batch-1)*BATCH
    selected=jobs[offset:offset+BATCH]
    r={"status":"V60_TPEX_MONTHLY_PLAN_COMPLETE","parent_report_sha256":PARENT_SHA,"issuer_month_jobs":len(jobs),
        "selected_jobs":selected,"selected_gap_keys":sum(len(j["dates"]) for j in selected),
        "total_tpex_gap_keys":44,"http_request_attempts":0,
        "volume_units_preserved_not_converted":True,"independent_source_date_anchor_verified":False,
        "absence_proves_suspension":False,"actual_fill_verified":False,"approved_new_rows":0,
        "approved_training_rows":0,"production_neon_writes":0,"line_messages_sent":0,"model_release":"BLOCKED","trade_authorized":False}
    if retrieve:
        replay=None
        dest=root/FOLDER
        if resume_batch is not None:
            first=replay_partial(root,jobs[0])
            if resume_batch==1:
                replay=first
            dest=root/f"v60-validation-tpex-monthly-resume-{resume_batch:02}"
        dest.mkdir(exist_ok=False)
        write_json(dest/"plan.json",r)
        r.update(capture(dest,selected,replay=replay))
        write_json(dest/"report.json",r)
    return r

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--root",type=Path,required=True)
    p.add_argument("--calendar-supplement",type=Path,required=True)
    p.add_argument("--retrieve",action="store_true")
    p.add_argument("--resume-batch",type=int,help="Select a numbered batch of at most eight jobs in a new evidence directory")
    a=p.parse_args()
    cal=load_frozen_calendar(a.root,a.calendar_supplement)
    if cal[-1]!="2026-11-27":
        raise ValueError("TPEX_MONTH_CALENDAR")
    r=run(a.root,cal,a.retrieve,resume_batch=a.resume_batch)
    print(json.dumps(r,indent=2,ensure_ascii=True,allow_nan=False))
    if r["status"].endswith("_PARTIAL"):
        raise SystemExit(2)

if __name__=="__main__":
    main()
