"""Dated TPEx dailyQuotes candidate bridge, historical research only."""
import hashlib
import json
from datetime import date,datetime,timezone
from pathlib import Path
import re
import requests
from scripts.v51_tpex_scope_diagnostic import CANDIDATE,PARAMS,JOIN_PIN,PIN as HTML_PIN
from scripts.v51_full_scope_technical import DATES,SECOND,bounded_full,read_bounded,write_json,_is_reparse,LIMIT
from src.tpex_dated_bulk_canary import clean_field,parse_day

JSON_LIMIT=4_000_000
BODY_PIN="505b3b6feab52ebe20cff2de9f97802c1ef0e0919492f10b32c52f4f7f2afdf9"
BODY_SIZE=2017282
STAMP="2026-12-01T04:57:20.715421+00:00"
FIELDS=("代號","名稱","收盤","漲跌","開盤","最高","最低","均價","成交股數",
        "成交金額(元)","成交筆數","最後買價","最後買量(張數)","最後賣價",
        "最後賣量(張數)","發行股數","次日參考價","次日漲停價","次日跌停價")

def params(d):
    if d not in DATES:
        raise ValueError("DAILY_QUOTES_DATE_SCOPE")
    return {"date":d.replace("-","/"),"response":"json"}

def select_table(raw,d,*,allowed_dates=DATES):
    if d not in allowed_dates or not 0<len(raw)<=JSON_LIMIT:
        raise ValueError("DAILY_QUOTES_INPUT")
    obj=json.loads(raw.decode("utf-8-sig"))
    if not isinstance(obj,dict) or obj.get("stat")!="ok" or obj.get("date")!=d.replace("-",""):
        raise ValueError("DAILY_QUOTES_ROOT_DATE_OR_STATUS")
    tables=obj.get("tables")
    if not isinstance(tables,list) or not tables or any(not isinstance(t,dict) for t in tables):
        raise ValueError("DAILY_QUOTES_TABLES")
    selected=[t for t in tables if t.get("title")=="上櫃股票行情"]
    if len(selected)!=1:
        raise ValueError("DAILY_QUOTES_TITLE")
    t=selected[0]
    day=date.fromisoformat(d)
    if t.get("date")!=f"{day.year-1911}/{day.month:02d}/{day.day:02d}":
        raise ValueError("DAILY_QUOTES_TABLE_DATE")
    fields=t.get("fields")
    if not isinstance(fields,list) or any(not isinstance(f,str) for f in fields) or tuple(map(clean_field,fields))!=FIELDS:
        raise ValueError("DAILY_QUOTES_FIELDS")
    rows=t.get("data")
    if not isinstance(rows,list) or not rows or any(not isinstance(r,list) or len(r)!=len(FIELDS) for r in rows):
        raise ValueError("DAILY_QUOTES_ROW_WIDTH")
    return t

def parse_full_json(raw,d,*,allowed_dates=DATES):
    t=select_table(raw,d,allowed_dates=allowed_dates)
    if d==SECOND and len(t["data"])!=13832:
        raise ValueError("DAILY_QUOTES_SECOND_ROW_PIN")
    # Reuse original numerical checks, but supply only the explicitly selected table.
    proof=parse_day({"stat":"ok","tables":[t]},date.fromisoformat(d),include_bars=True)
    out={}
    for b in proof["bars"]:
        s=b["stock_id"]
        if re.fullmatch(r"[1-9][0-9]{3}",s) and s not in ("1589","1808") and b["volume"]>0:
            out["tpex",s]=b
    if len(out)<500:
        raise ValueError("DAILY_QUOTES_COVERAGE")
    return out

def pinned_candidate(report_path):
    r=json.loads(read_bounded(report_path,LIMIT))
    if (r.get("status")!="TPEx_FULL_SCOPE_SCHEMA_DIAGNOSTIC_COMPLETE"
        or r.get("legacy_html_sha256")!=HTML_PIN or r.get("legacy_html_shape",{}).get("visible_dates")!=["115/11/30"]
        or r.get("prior_901_join_verified_by_report") is not True
        or r.get("quote_source_admitted") is not False or r.get("model_release")!="BLOCKED"):
        raise ValueError("DAILY_QUOTES_DIAGNOSTIC_DRIFT")
    expected={"source":CANDIDATE,"params":PARAMS,"http_status":200,"size":BODY_SIZE,
              "raw_sha256":BODY_PIN,"captured_at_utc":STAMP}
    if r.get("candidate_source")!={**expected,"status":"STRUCTURE_ONLY_NOT_ADMITTED"}:
        raise ValueError("DAILY_QUOTES_REPORT_PIN")
    folder=report_path.with_suffix("")
    receipt=folder/"candidate.receipt.json"
    body=folder/"candidate.response"
    if any(_is_reparse(p) for p in (report_path,folder,receipt,body)):
        raise ValueError("DAILY_QUOTES_REPARSE")
    if json.loads(read_bounded(receipt,16384))!=expected:
        raise ValueError("DAILY_QUOTES_RECEIPT_PIN")
    raw=read_bounded(body,JSON_LIMIT)
    if len(raw)!=BODY_SIZE or hashlib.sha256(raw).hexdigest()!=BODY_PIN:
        raise ValueError("DAILY_QUOTES_BODY_PIN")
    return raw,{"date":SECOND,**expected,"reused_saved_bytes":True}

def fetch_candidate(d,dest):
    if d==SECOND:
        raise ValueError("DAILY_QUOTES_SECOND_MUST_REUSE")
    query=params(d)
    with requests.get(CANDIDATE,params=query,headers={"Accept":"application/json","User-Agent":"TwStockResearch/1.0"},
                      timeout=(10,35),stream=True,allow_redirects=False) as response:
        if response.status_code!=200:
            raise ValueError("HTTP_STATUS_"+str(response.status_code))
        raw=bounded_full(response.iter_content(65536),JSON_LIMIT)
    r={"date":d,"source":CANDIDATE,"params":query,"http_status":200,"size":len(raw),
       "raw_sha256":hashlib.sha256(raw).hexdigest(),"captured_at_utc":datetime.now(timezone.utc).isoformat()}
    path=dest/("tpex-full-"+d+".response.json")
    with path.open("xb") as f:
        f.write(raw)
    write_json(dest/("tpex-full-"+d+".receipt.json"),r)
    if read_bounded(path,JSON_LIMIT)!=raw:
        raise ValueError("DAILY_QUOTES_READBACK")
    return raw,r
