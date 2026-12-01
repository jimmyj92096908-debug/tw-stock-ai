"""One controlled Dec 1 valuation source probe; no admission to scoring or UI."""
import argparse
from datetime import datetime,timezone
import json
from pathlib import Path
import re
import time
import requests
from scripts.v51_daily_increment_research import SIGNAL,time_gate
from scripts.v51_next_session_technical import capture,error_code
from scripts.v51_volume_basis_audit import request
from scripts.v51_full_scope_technical import write_json,_is_reparse

JOBS=(
    ("twse","https://www.twse.com.tw/rwd/zh/afterTrading/BWIBBU_d",
     {"date":"20261201","selectType":"ALL","response":"json"}),
    ("tpex","https://www.tpex.org.tw/www/zh-tw/afterTrading/peQryDate",
     {"date":"2026/12/01","response":"json"}),
)
DATES={"20261201","2026/12/01","2026-12-01","115/12/01","1151201"}

def safe(v):
    if isinstance(v,str):
        return v[:180]
    if type(v) is int:
        return v
    return None

def table_shape(t):
    if not isinstance(t,dict):
        raise ValueError("VALUATION_TABLE_SCHEMA")
    f=t.get("fields")
    d=t.get("data")
    return {"title":safe(t.get("title")),"date":safe(t.get("date")),
            "fields":[safe(x) for x in f[:80]] if isinstance(f,list) else None,
            "rows":len(d) if isinstance(d,list) else None,
            "row_widths":sorted({len(x) if isinstance(x,list) else -1 for x in d})[:20] if isinstance(d,list) else None,
            "total":safe(t.get("total"))}

def inspect(raw):
    obj=json.loads(raw.decode("utf-8-sig"))
    if not isinstance(obj,dict):
        raise ValueError("VALUATION_ROOT_SCHEMA")
    tables=obj.get("tables",[])
    if not isinstance(tables,list) or len(tables)>20:
        raise ValueError("VALUATION_TABLE_BOUND")
    root=table_shape(obj)
    found=[table_shape(t) for t in tables]
    status=safe(obj.get("stat"))
    actual=safe(obj.get("date"))
    candidate=(status in ("OK","ok") and str(actual) in DATES
               and any((t["rows"] or 0)>=500 and t["fields"] for t in [root,*found]))
    return {"body_status":status,"body_date":actual,"root_keys":sorted(obj.keys())[:40],
            "root_table":root,"tables":found,"date_status_and_minimum_rows_candidate":bool(candidate)}

def probe(root,output):
    root=Path(root)
    output=Path(output)
    if (not root.is_dir() or any(_is_reparse(p) for p in (root,*root.parents))
        or output.parent.resolve()!=root.resolve() or output.suffix!=".json"
        or output.exists() or output.is_symlink()):
        raise ValueError("VALUATION_OUTPUT_ROOT")
    if not time_gate(datetime.now(timezone.utc)):
        raise ValueError("VALUATION_TIME_GATE")
    dest=output.with_suffix("")
    dest.mkdir(exist_ok=False)
    report={"status":"VALUATION_SOURCE_PROBE_ONLY","signal_date":SIGNAL,
            "http_request_attempts":0,"receipts":[],"valuation_rows_admitted":0,
            "model_fit_runs":0,"production_neon_writes":0,"line_messages_sent":0,
            "model_release":"BLOCKED","trade_authorized":False}
    for m,url,params in JOBS:
        if report["http_request_attempts"]:
            time.sleep(20)
        if not time_gate(datetime.now(timezone.utc)):
            break
        rec={"market":m,"kind":"valuation","date":SIGNAL}
        report["http_request_attempts"]+=1
        try:
            raw,receipt=capture(dest,m+"-valuation",url,params,lambda:request(url,params))
            rec.update(receipt)
            rec.update(inspect(raw),status="SOURCE_SHAPE_CAPTURED")
        except (ValueError,KeyError,TypeError,OSError,requests.RequestException) as e:
            rec.update(status="BLOCKED",error_type=type(e).__name__,error_code=error_code(e))
        report["receipts"].append(rec)
        print(m,rec["status"],flush=True)
    write_json(output,report)
    return report

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--root",type=Path,required=True)
    p.add_argument("--output",type=Path,required=True)
    p.add_argument("--retrieve-two",action="store_true",required=True)
    a=p.parse_args()
    print(json.dumps(probe(a.root,a.output),ensure_ascii=False,indent=2,allow_nan=False))

if __name__=="__main__":
    main()
