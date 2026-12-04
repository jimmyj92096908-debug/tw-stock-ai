"""V110J: read-only month inventory and conservative candidate schema checks."""
import argparse
from collections import Counter
import csv
import json
from pathlib import Path
from scripts import v110_tpex_month_context_parser as i

p=i.p
require=i.require
PILOT_SHA="deb84424a996e17a8f89e5aac0e3e3be8ee45c3e56873075212492db5f43c28f"

def plan(cal):
    require(bool(cal) and list(cal)==sorted(set(cal)),"CALENDAR")
    return dict(sorted(Counter(d[:7] for d in cal).items()))

def inventory(inputs,cal,pilots):
    months=plan(cal)
    require(inputs.is_dir() and not p._is_reparse(inputs),"INPUT_SCOPE")
    files={f.stem:f for f in inputs.glob("*.csv")}
    require(set(files)<=set(months),"UNEXPECTED_CSV_MONTH")
    require(set(pilots)<=set(files),"MISSING_PILOT")
    reports=[];schemas={};bases={};matched=0
    for month,n in months.items():
        if month not in files:
            reports.append({"month":month,"status":"MISSING_FILE","reference_dates":n,"matched_dates":0})
            continue
        path=files[month]
        require(path.is_file() and not p._is_reparse(path),"INPUT_FILE")
        raw=p.read_bounded(path,i.h.MAX_BYTES)
        if month in pilots:
            require(p.sha(raw)==pilots[month]["sha256"] and len(raw)==pilots[month]["bytes"],"PILOT_BYTES")
        try:
            x=i.parse(raw,month,cal)
        except (ValueError,csv.Error) as exc:
            reports.append({"month":month,"status":"SOURCE_REVIEW","sha256":p.sha(raw),
                "bytes":len(raw),"reference_dates":n,"matched_dates":0,"reason":str(exc)})
            continue
        if month in pilots:
            require(x==pilots[month],"PILOT_PARSE_PARITY")
        labels=tuple(sorted(z["label"] for z in x["columns"]))
        schema="|".join(labels)
        schemas.setdefault(schema,[]).append(month)
        for z in x["columns"]:
            bases.setdefault(z["label"],{}).setdefault(z["base"],[]).append(month)
        blanks=sum(z["value_counts"].get("blank",0) for z in x["columns"])
        positive=sum(z["value_counts"].get("positive_numeric",0) for z in x["columns"])
        ok=x["status"]=="DATE_MATCHED_VALUE_REVIEW" and x["unreviewed_token_count"]==0 and blanks==0
        matched+=x["matched_dates"]
        reports.append({**x,"status":"MONTH_CANDIDATE_COMPLETE" if ok else "SOURCE_REVIEW",
            "blank_value_count":blanks,"positive_numeric_cells_whole_month":positive})
    good=[z for z in reports if z["status"]=="MONTH_CANDIDATE_COMPLETE"]
    missing=[z["month"] for z in reports if z["status"]=="MISSING_FILE"]
    review=[z["month"] for z in reports if z["status"]=="SOURCE_REVIEW"]
    return {"reference_months":len(months),"reference_sessions":len(cal),
        "saved_months":len(files),"candidate_complete_months":len(good),
        "matched_dates_observed":matched,"candidate_complete_dates":sum(z["matched_dates"] for z in good),
        "missing_months":missing,"source_review_months":review,
        "schema_groups":[{"labels":k.split("|"),"months":v} for k,v in sorted(schemas.items())],
        "base_changes":{k:v for k,v in bases.items() if len(v)>1},
        "reports":reports}

def run(root,archive,inputs,parent,pilot):
    root,archive,inputs,parent,pilot=map(lambda x:Path(x).absolute(),(root,archive,inputs,parent,pilot))
    require(pilot.parent==root and not p._is_reparse(pilot),"PILOT_SCOPE")
    raw=p.read_bounded(pilot,8*1024*1024)
    require(p.sha(raw)==PILOT_SHA,"V110I_PILOT_SHA")
    r=i.decode(raw)
    require(r["status"]=="V110I_MONTH_CONTEXT_RESEARCH_COMPLETE" and r["pilot_months"]==r["date_matched_months"]==3
        and r["pilot_reference_dates"]==r["pilot_matched_dates"]==46
        and r["approved_training_rows"]==r["approved_total_return_rows"]==r["model_fit_runs"]==0
        and r["model_release"]=="BLOCKED","PILOT_GATE")
    require(json.loads(json.dumps(i.run(root,archive,inputs,parent),ensure_ascii=False))==r,"V110I_REPLAY_PARITY")
    ref=i.h.g.gate(archive)
    cal=sorted({z["date"] for z in ref["rows"]})
    require(len(cal)==1216 and len(plan(cal))==61,"CALENDAR_PARITY")
    x=inventory(inputs,cal,{z["month"]:z for z in r["reports"]})
    status=("V110J_SOURCE_REVIEW" if x["source_review_months"] or x["base_changes"] else
        "V110J_HISTORY_CANDIDATE_COMPLETE" if not x["missing_months"] else "V110J_MONTH_INVENTORY_COMPLETE")
    return {"status":status,"pilot_sha256":PILOT_SHA,"archive_sha256":i.h.g.ARCHIVE_SHA,
        "source_page":i.h.SOURCE,**x,"source_origin_authenticated":False,
        "sector_price_rows_admitted":0,"sector_total_return_rows_admitted":0,
        "historical_availability_verified":False,"historical_sector_membership_verified":False,
        "tpex_sector_history_verified":False,"approved_training_rows":0,"approved_total_return_rows":0,
        "model_fit_runs":0,"http_requests":0,"production_neon_writes":0,"line_messages_sent":0,
        "trade_authorized":False,"model_release":"BLOCKED"}

def main():
    ap=argparse.ArgumentParser(description=__doc__)
    for n in ("root","archive","inputs","parent","pilot","output"):ap.add_argument("--"+n,type=Path,required=True)
    x=ap.parse_args()
    require(x.output.absolute().parent==x.root.absolute() and x.output.suffix==".json"
        and not x.output.exists() and not x.output.is_symlink(),"OUTPUT_SCOPE")
    r=run(x.root,x.archive,x.inputs,x.parent,x.pilot)
    p.write_json(x.output,r)
    print(json.dumps({**r,"reports":len(r["reports"]),"schema_groups":len(r["schema_groups"])},
        ensure_ascii=False,indent=2,allow_nan=False));print(x.output)

if __name__=="__main__":main()
