"""V110M: immutable, offline TPEx index value archive. No model admission."""
import argparse
from collections import Counter
from datetime import date
from decimal import Decimal
import json
from pathlib import Path
from scripts import v110_tpex_xlsx_monthly_backfill as l

p=l.p
require=l.require
PARENT_SHA="1aacb43b21e3f9ea8c480c6a784d9c0f60bb2701579b3aa7ec83f9380137a75f"
EXPECTED_KIND=25619
EXPECTED_OUTSIDE=684

def replay_gate(prior,replay):
    require(prior["status"]=="V110L_HISTORY_CANDIDATE_COMPLETE"
        and prior["reference_months"]==prior["saved_source_jobs"]==prior["candidate_complete_months"]==61
        and prior["reference_sessions"]==prior["candidate_complete_dates"]==1216
        and prior["endpoint_pilot_verified"] is True and prior["pilot_source_matched_months"]==3
        and prior["missing_months"]==[] and prior["stop_reason"] is None
        and prior["http_request_attempts"]==10 and prior["cache_bytes"]==1298014
        and prior["model_release"]=="BLOCKED","PARENT_GATE")
    require(replay["http_request_attempts"]==0,"OFFLINE_REQUIRED")
    require({**prior,"http_request_attempts":0}==replay,"PARENT_REPLAY_PARITY")
    for key in ("sector_price_rows_admitted","sector_total_return_rows_admitted",
                "approved_training_rows","approved_total_return_rows","model_fit_runs",
                "production_neon_writes","line_messages_sent"):
        require(type(prior[key]) is int and prior[key]==0,"SAFETY_"+key)
    for key in ("historical_availability_verified","historical_sector_membership_verified",
                "tpex_sector_history_verified","source_origin_authenticated","trade_authorized"):
        require(prior[key] is False,"SAFETY_"+key)
    require(len(prior["jobs"])==61 and sum(z["compared_pilot_cells"] for z in prior["jobs"])==2640,"JOB_GATE")

def collect(store,cal,jobs,pilots):
    months=l.j.plan(cal)
    require([z["month"] for z in jobs]==list(months),"MONTH_ROSTER")
    require(set(pilots)==set(l.PILOTS),"PILOT_ROSTER")
    old=l.signature(pilots["2021-11"])
    reduced=old-{"線上遊戲業指數","線上遊戲業報酬指數"}
    new=l.signature(pilots["2023-07"])
    days=set(cal);rows=[];outside=[];bases={};schema_counts=Counter();seen=set()
    for job in jobs:
        month=job["month"];path=store/month/"source.xlsx"
        require(not p._is_reparse(path) and not p._is_reparse(path.parent),"SOURCE_SCOPE")
        raw=p.read_bounded(path,l.MAX_RAW)
        require(p.sha(raw)==job["sha256"]==job["source_sha256"] and len(raw)==job["bytes"],"SOURCE_PIN")
        z=l.x.workbook_table(raw,month,cal)
        expected=old if month<"2022-01" else reduced if month<"2023-07" else new
        require(set(z["bases"])==expected==set(job["schema_labels"]),"HISTORICAL_SCHEMA")
        require(z["bases"]==job["index_bases"] and z["panels"]==job["panels"],"SOURCE_METADATA_PARITY")
        require(all(z[k]==job[k] for k in ("matched_dates","monthly_date_rows","price_columns","total_return_columns")),"SOURCE_COUNT_PARITY")
        schema_counts[len(expected)//2]+=1
        for label,base in z["bases"].items():
            require(bases.setdefault(label,base)==base,"BASE_DRIFT")
        for (d,label),value in sorted(z["values"].items()):
            require(d.startswith(month+"-") and isinstance(value,Decimal) and value.is_finite() and value>0,"VALUE_SCOPE")
            require((d,label) not in seen and date.fromisoformat(bases[label])<=date.fromisoformat(d),"VALUE_KEY_OR_BASE")
            seen.add((d,label))
            kind="total_return" if label.endswith("報酬指數") else "price"
            row={"market":"tpex","date":d,"index_label":label,
                "sector_label":label[:-4] if kind=="total_return" else label[:-2],
                "kind":kind,"base_date":bases[label],"close":format(value,"f"),
                "source_month":month,"source_sha256":job["sha256"],
                "source_url":job["url"],"captured_at_utc":job["captured_at_utc"],
                "historical_available_at":None,"model_admitted":False}
            (rows if d in days else outside).append(row)
    rows.sort(key=lambda r:(r["date"],r["index_label"]))
    outside.sort(key=lambda r:(r["date"],r["index_label"]))
    require({r["date"] for r in rows}==days,"ARCHIVE_CALENDAR")
    require(all(r["date"]<min(cal) or r["date"]>max(cal) for r in outside),"OUTSIDE_WINDOW")
    counts=Counter(r["kind"] for r in rows)
    require(counts["price"]==counts["total_return"],"PAIR_COUNTS")
    return {"rows":rows,"outside_window_rows":outside,"kind_counts":dict(counts),
        "schema_month_counts":dict(sorted(schema_counts.items())),
        "index_base_dates":dict(sorted(bases.items())),
        "reference_sessions":len(days),"outside_window_dates":sorted({r["date"] for r in outside})}

def run(root,archive,inputs,parent,pilot,inventory,failed,store,history):
    root,archive,inputs,parent,pilot,inventory,failed,store,history=map(
        lambda q:Path(q).absolute(),(root,archive,inputs,parent,pilot,inventory,failed,store,history))
    require(history.parent==root and history.is_file() and not p._is_reparse(history)
        and store.is_dir() and not p._is_reparse(store),"PRIVATE_SCOPE")
    raw=p.read_bounded(history,16*1024*1024)
    require(p.sha(raw)==PARENT_SHA,"V110L_HISTORY_SHA")
    prior=l.j.i.decode(raw)
    replay=l.run(root,archive,inputs,parent,pilot,inventory,failed,store,0)
    replay_gate(prior,replay)
    cal=sorted({z["date"] for z in l.j.i.h.g.gate(archive)["rows"]})
    r=l.j.i.decode(p.read_bounded(pilot,8*1024*1024))
    result=collect(store,cal,prior["jobs"],{z["month"]:z for z in r["reports"]})
    require(result["kind_counts"]=={"price":EXPECTED_KIND,"total_return":EXPECTED_KIND}
        and len(result["outside_window_rows"])==EXPECTED_OUTSIDE
        and len(result["outside_window_dates"])==17
        and result["schema_month_counts"]=={19:18,20:2,22:41},"FULL_ARCHIVE_COUNTS")
    return {"status":"V110M_TPEX_VALUE_ARCHIVE_RESEARCH_COMPLETE","parent_sha256":PARENT_SHA,
        "reference_months":61,"source_jobs":prior["jobs"],
        "price_rows":EXPECTED_KIND,"total_return_rows":EXPECTED_KIND,
        "in_window_rows":2*EXPECTED_KIND,"excluded_outside_window_rows":EXPECTED_OUTSIDE,
        **result,"source_origin_authenticated":False,"historical_availability_verified":False,
        "historical_sector_membership_verified":False,"sector_price_rows_admitted":0,
        "sector_total_return_rows_admitted":0,"approved_training_rows":0,"approved_total_return_rows":0,
        "model_fit_runs":0,"http_requests":0,"production_neon_writes":0,"line_messages_sent":0,
        "trade_authorized":False,"model_release":"BLOCKED"}

def main():
    ap=argparse.ArgumentParser(description=__doc__)
    names=("root","archive","inputs","parent","pilot","inventory","failed","store","history","output")
    for name in names:ap.add_argument("--"+name,type=Path,required=True)
    a=ap.parse_args()
    require(a.output.absolute().parent==a.root.absolute() and a.output.suffix==".json"
        and not a.output.exists() and not a.output.is_symlink(),"OUTPUT_SCOPE")
    r=run(*(getattr(a,n) for n in names[:-1]))
    p.write_json(a.output,r)
    print(json.dumps({**r,"rows":len(r["rows"]),"outside_window_rows":len(r["outside_window_rows"]),
        "source_jobs":len(r["source_jobs"])},ensure_ascii=False,indent=2,allow_nan=False))
    print(a.output)

if __name__=="__main__":main()
