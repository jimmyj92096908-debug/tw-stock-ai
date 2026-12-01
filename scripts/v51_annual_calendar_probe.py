"""Bounded official annual schedule probe; never starts a scheduler."""
import argparse
from datetime import date,timedelta
import hashlib
import json
from pathlib import Path
import re
import requests
from scripts.v51_next_session_technical import capture,error_code
from scripts.v51_volume_basis_audit import request
from scripts.v51_full_scope_technical import write_json
from scripts.v51_archive_reconcile import _is_reparse

URL="https://www.twse.com.tw/rwd/zh/holidaySchedule/holidaySchedule"
OPEN_NAMES={"國曆新年開始交易日","農曆春節前最後交易日","農曆春節後開始交易日"}
SETTLEMENT_ONLY="市場無交易，僅辦理結算交割作業"
MAX_BYTES=256000

def params(year):
    if type(year) is not int or year not in (2026,2027):
        raise ValueError("SCHEDULE_YEAR_NOT_ADMITTED")
    return {"queryYear":str(year),"response":"json"}

def unique(pairs):
    obj={}
    for k,v in pairs:
        if k in obj:
            raise ValueError("SCHEDULE_DUPLICATE_KEY")
        obj[k]=v
    return obj

def parse_schedule(raw,year):
    params(year)
    if not isinstance(raw,bytes) or not 0<len(raw)<=MAX_BYTES:
        raise ValueError("SCHEDULE_BYTE_LIMIT")
    obj=json.loads(raw.decode("utf-8-sig"),object_pairs_hook=unique)
    if not isinstance(obj,dict) or obj.get("stat")!="ok":
        raise ValueError("SCHEDULE_STATUS")
    if (obj.get("date")!=f"{year}0101" or str(obj.get("queryYear"))!=str(year)
        or obj.get("title")!=f"{year-1911} 年市場開休市日期"):
        raise ValueError("SCHEDULE_RETURNED_YEAR_MISMATCH")
    rows=obj.get("data")
    if (obj.get("fields")!=["日期","名稱","說明"] or not isinstance(rows,list)
        or not 10<=len(rows)<=80 or type(obj.get("total")) is not int or obj["total"]!=len(rows)):
        raise ValueError("SCHEDULE_SCHEMA")
    closed=[]
    opened=[]
    previous=None
    for row in rows:
        if not isinstance(row,list) or len(row)!=3 or any(not isinstance(x,str) for x in row):
            raise ValueError("SCHEDULE_ROW")
        day,name,note=row
        d=date.fromisoformat(day)
        if d.isoformat()!=day or d.year!=year or (previous is not None and day<=previous):
            raise ValueError("SCHEDULE_DATE_ORDER_OR_YEAR")
        previous=day
        if name in OPEN_NAMES:
            if d.weekday()>=5:
                raise ValueError("SCHEDULE_WEEKEND_OPEN_UNSUPPORTED")
            opened.append(day)
        elif name==SETTLEMENT_ONLY or re.search(r"放假|補假|休市|不交易",note):
            closed.append(day)
        else:
            raise ValueError("SCHEDULE_UNCLASSIFIED_ROW")
    if (len(opened)!=3 or {r[1] for r in rows if r[0] in opened}!=OPEN_NAMES
        or f"{year}-01-01" not in closed or f"{year}-12-25" not in closed):
        raise ValueError("SCHEDULE_EXPECTED_ANCHORS")
    return {"year":year,"planned_closed_dates":closed,"named_open_dates":opened,
            "source_rows":len(rows),"planned_only":True}

def planned_tail(schedule,start,end):
    a,b=date.fromisoformat(start),date.fromisoformat(end)
    if a.year!=schedule["year"] or b.year!=a.year or b<a:
        raise ValueError("SCHEDULE_RANGE")
    closed=set(schedule["planned_closed_dates"])
    result=[]
    while a<=b:
        d=a.isoformat()
        if a.weekday()<5 and d not in closed:
            result.append(d)
        a+=timedelta(days=1)
    return result

def probe(root,output,year,*,fetcher=request):
    if (not root.is_dir() or _is_reparse(root) or output.parent.resolve()!=root.resolve()
        or output.suffix!=".json" or output.exists() or output.is_symlink()):
        raise ValueError("SCHEDULE_OUTPUT")
    p=params(year)
    dest=output.with_suffix("")
    dest.mkdir(exist_ok=False)
    report={"status":"ANNUAL_SCHEDULE_PROBE_BLOCKED","requested_year":year,
            "http_request_attempts":1,"source":URL,"params":p,"research_only":True,
            "official_dual_market_calendar_verified":False,"emergency_closure_coverage_verified":False,
            "live_scheduler_enabled":False,"model_release":"BLOCKED","production_neon_writes":0,
            "line_messages_sent":0,"new_predictions_issued":0}
    try:
        raw,r=capture(dest,"twse-annual",URL,p,lambda:fetcher(URL,p))
        report["receipt"]=r
        schedule=parse_schedule(raw,year)
        report.update(status="TWSE_PLANNED_SCHEDULE_CANDIDATE",schedule=schedule,
                      planned_session_count=len(planned_tail(schedule,f"{year}-01-01",f"{year}-12-31")))
        if year==2026:
            report["december_planned_sessions"]=planned_tail(schedule,"2026-12-01","2026-12-31")
    except (ValueError,TypeError,KeyError,OSError,requests.RequestException) as e:
        report.update(error_type=type(e).__name__,error_code=error_code(e))
        if "receipt" in report:
            try:
                obj=json.loads(raw)
                if isinstance(obj,dict):
                    report["returned_year_fields"]={k:obj[k] for k in ("date","queryYear","title")
                        if k in obj and isinstance(obj[k],(str,int)) and len(str(obj[k]))<=80}
            except (ValueError,TypeError):
                pass
    write_json(output,report)
    return report

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--root",type=Path,required=True)
    p.add_argument("--output",type=Path,required=True)
    p.add_argument("--year",type=int,required=True,choices=(2026,2027))
    p.add_argument("--retrieve-one",action="store_true",required=True)
    a=p.parse_args()
    print(json.dumps(probe(a.root,a.output,a.year),indent=2,allow_nan=False))

if __name__=="__main__":
    main()
