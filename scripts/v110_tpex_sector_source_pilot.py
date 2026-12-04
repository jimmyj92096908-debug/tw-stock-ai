"""Offline schema reconnaissance for three official TPEx monthly sector CSV exports."""
import argparse
import csv
from collections import Counter
from datetime import date
import io
import json
from pathlib import Path
import re
from scripts import v110_sector_membership_event_pilot as g

p=g.p
require=p.require
SOURCE="https://www.tpex.org.tw/zh-tw/mainboard/trading/statistics/indices/daily-sector.html"
MONTHS=("2021-11","2023-07","2026-10")
MAX_BYTES=2*1024*1024

def date_cell(value):
    v=value.strip()
    m=re.fullmatch(r"(\d{2,4})[/-](\d{1,2})[/-](\d{1,2})",v)
    if not m:return None
    y,mo,d=map(int,m.groups())
    if len(m[1])<4:y+=1911
    try:return date(y,mo,d).isoformat()
    except ValueError:return None

def inspect(raw,month,calendar):
    require(isinstance(month,str) and re.fullmatch(r"[0-9]{4}-(?:0[1-9]|1[0-2])",month) and 0<len(raw)<=MAX_BYTES,"INPUT_SCOPE")
    decoded=None
    for enc in ("utf-8-sig","cp950"):
        try:decoded=raw.decode(enc);break
        except UnicodeDecodeError:continue
    require(decoded is not None and "\x00" not in decoded,"CSV_ENCODING")
    require(not decoded.lstrip().startswith(("<","{","[")),"NOT_CSV")
    rows=list(csv.reader(io.StringIO(decoded,newline=""),strict=True))
    require(0<len(rows)<=5000 and all(len(r)<=256 for r in rows),"CSV_SHAPE")
    expected={d for d in calendar if d.startswith(month+"-")}
    require(bool(expected),"REFERENCE_MONTH")
    observations=[];headers=[]
    for i,r in enumerate(rows,1):
        if not r or not any(x.strip() for x in r):continue
        # No day-only guessing, no header normalization, no price admission.
        d=date_cell(r[0])
        if d is None:
            if len(headers)<24:headers.append({"row":i,"cells":r})
        else:observations.append({"row":i,"date":d,"width":len(r)})
    counts=Counter(x["date"] for x in observations)
    matched=sorted(expected & counts.keys())
    outside_month=sorted(d for d in counts if not d.startswith(month+"-"))
    outside_window=sorted(d for d in counts if d.startswith(month+"-") and d not in expected)
    duplicates=sorted(d for d,n in counts.items() if n>1)
    missing=sorted(expected-counts.keys())
    status="DATE_ROWS_MATCHED_SCHEMA_REVIEW" if not (outside_month or duplicates or missing) else "SOURCE_REVIEW"
    return {"month":month,"status":status,"sha256":p.sha(raw),"bytes":len(raw),
        "encoding":enc,"csv_rows":len(rows),"column_width_counts":dict(sorted(Counter(len(r) for r in rows).items())),
        "reference_dates":len(expected),"matched_dates":len(matched),"missing_dates":missing,
        "outside_month_dates":outside_month,"outside_reference_dates":outside_window,
        "duplicate_date_rows":duplicates,"date_rows":observations,
        "non_date_row_samples":headers,"first_date_row":None if not observations else rows[observations[0]["row"]-1],
        "last_date_row":None if not observations else rows[observations[-1]["row"]-1],
        "source_bytes_manually_supplied":True,"source_origin_authenticated":False,
        "sector_price_rows_admitted":0}

def run(root,archive,inputs):
    root,archive,inputs=map(lambda x:Path(x).absolute(),(root,archive,inputs))
    require(root==archive.parent==inputs.parent and not p._is_reparse(archive)
        and not any(p._is_reparse(x) or not x.is_dir() or (x/".git").exists()
            for x in (root,inputs,*root.parents)),"PRIVATE_SCOPE")
    ref=g.gate(archive)
    cal=sorted({r["date"] for r in ref["rows"]})
    require(len(cal)==1216,"REFERENCE_CALENDAR")
    results=[]
    for month in MONTHS:
        path=inputs/(month+".csv")
        require(path.is_file() and not p._is_reparse(path),"INPUT_FILE "+month)
        results.append(inspect(p.read_bounded(path,MAX_BYTES),month,cal))
    return {"status":"V110H_TPEX_SECTOR_SCHEMA_REVIEW","source_page":SOURCE,
        "archive_sha256":g.ARCHIVE_SHA,"reference_sessions":len(cal),"pilot_months":len(results),
        "date_matched_months":sum(r["status"]=="DATE_ROWS_MATCHED_SCHEMA_REVIEW" for r in results),
        "pilot_reference_dates":sum(r["reference_dates"] for r in results),
        "pilot_matched_dates":sum(r["matched_dates"] for r in results),
        "reports":results,"sector_price_rows_admitted":0,"source_origin_authenticated":False,
        "historical_sector_membership_verified":False,"historical_availability_verified":False,
        "tpex_sector_history_verified":False,"approved_training_rows":0,"approved_total_return_rows":0,
        "model_fit_runs":0,"http_requests":0,"production_neon_writes":0,"line_messages_sent":0,
        "trade_authorized":False,"model_release":"BLOCKED"}

def main():
    ap=argparse.ArgumentParser(description=__doc__)
    for n in ("root","archive","inputs","output"):ap.add_argument("--"+n,type=Path,required=True)
    x=ap.parse_args()
    require(x.output.absolute().parent==x.root.absolute() and x.output.suffix==".json"
        and not x.output.exists() and not x.output.is_symlink(),"OUTPUT_SCOPE")
    r=run(x.root,x.archive,x.inputs)
    p.write_json(x.output,r)
    print(json.dumps(r,ensure_ascii=False,indent=2,allow_nan=False));print(x.output)

if __name__=="__main__":main()
