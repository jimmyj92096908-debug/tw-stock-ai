"""Retrospective TWSE sector relative strength; no historical membership admission."""
import argparse
from collections import Counter
from decimal import Decimal as D
import json
from pathlib import Path
from scripts import v110_resumable_sector_history as b

p=b.p
require=p.require
a=b.a
PARENT_SHA="77c8321e8bb39f9b585b8b47cbbb70fcb9bfa51a9fe9d5461c13908a55bda0e1"
WINDOWS=(20,60,120)

def gate(path):
    raw=p.read_bounded(path,a.e.c.MAX)
    require(p.sha(raw)==PARENT_SHA,"V110B_PARENT_SHA")
    r=b.decode(raw)
    require(r["status"]=="V110B_BATCH_COMPLETE" and r["parent_report_sha256"]==a.PARENT_SHA
        and r["pilot_report_sha256"]==b.PILOT_SHA and r["calendar_sha256"]==a.e.b.a.e.d.a.h.g.f.EXPECTED_HASH
        and r["reference_sessions"]==1216 and r["pilot_dates_replayed"]==3
        and r["previous_saved_dates"]==123 and r["new_saved_dates"]==r["http_request_attempts"]==24
        and r["saved_dates"]==r["matched_dates"]==147 and r["remaining_dates"]==1069
        and r["contiguous_matched_prefix_sessions"]==145 and r["sector_candidate_rows"]==4271
        and r["cache_bytes"]==3144415 and r["stop_reason"] is None and len(r["manifest"])==147
        and r["status_counts"]=={b.GOOD:147}
        and r["approved_training_rows"]==r["approved_total_return_rows"]==r["model_fit_runs"]==0
        and r["production_neon_writes"]==r["line_messages_sent"]==0 and r["trade_authorized"] is False
        and r["model_release"]=="BLOCKED","PARENT_GATE")
    return r

def replay(store,cal,idx,prior,r):
    require(store.is_dir() and not p._is_reparse(store),"CACHE_SCOPE")
    manifest=r["manifest"];dates=[z["date"] for z in manifest]
    require(dates==sorted(set(dates)) and set(dates)==set(cal[:145])|set(b.PILOT_DATES),"MANIFEST_DATES")
    require(set(prior)==set(b.PILOT_DATES),"PILOT_DATES")
    records={};labels=Counter();ignored=Counter();size=0
    for z in manifest:
        day=z["date"]
        require(set(z)=={"date","sha256","bytes","status","sector_count"} and z["status"]==b.GOOD,"MANIFEST_SCHEMA")
        if day in prior:rec,x=prior[day]
        else:
            folder=store/day
            rec,x=b.read_job(folder,day,idx[day])
            size+=sum(f.stat().st_size for f in folder.iterdir())
        require(x["status"]==b.GOOD and rec["sha256"]==z["sha256"] and rec["bytes"]==z["bytes"]
            and x["sector_count"]==z["sector_count"]==len(x["sector_closes"]),"MANIFEST_PARITY")
        records[day]={k:a.e.c.numeric(v) for k,v in x["sector_closes"].items()}
        labels.update(records[day].keys());ignored.update(x["unclassified_index_labels"])
    require(size==r["cache_bytes"] and dict(labels)==r["sector_label_session_counts"]
        and dict(ignored)==r["unclassified_label_session_counts"]
        and sum(labels.values())==r["sector_candidate_rows"],"REPLAY_COUNTS")
    return records

def factor(closes,bench,w):
    require(len(closes)==len(bench) and len(closes)>=w+1,"WINDOW")
    require(all(isinstance(x,D) and x.is_finite() and x>0 for x in closes+bench),"PRICE")
    g=closes[-1]/closes[-w-1];m=bench[-1]/bench[-w-1]
    ratio=g/m
    ma=sum(closes[-w:])/w
    return {"sector_return_percent":round(float(100*(g-1)),6),
        "market_return_percent":round(float(100*(m-1)),6),
        "relative_return_percent":round(float(100*(ratio-1)),6),
        "relative_direction":"OUTPERFORM" if ratio>1 else "UNDERPERFORM" if ratio<1 else "TIE",
        "above_ma":closes[-1]>ma,"positive_absolute_return":g>1}

def integrate(cal,idx,records):
    require(list(cal)==sorted(set(cal)) and set(cal)==set(idx) and set(records)<=set(cal),"CALENDAR")
    history={};rows=[];last=-2
    for j,day in enumerate(cal):
        if day not in records:continue
        if j!=last+1:history={}
        current=records[day]
        require(all(k in a.LABELS and isinstance(x,D) and x.is_finite() and x>0 for k,x in current.items()),"SECTOR_PRICE")
        history={k:history.get(k,[])+[x] for k,x in current.items()}
        for label,seq in sorted(history.items()):
            vals={}
            for w in WINDOWS:
                vals[str(w)]=factor(seq[-w-1:],[idx[d] for d in cal[j-w:j+1]],w) if len(seq)>=w+1 else None
            rows.append({"date":day,"sector_label":label,"close":format(current[label],"f"),
                "contiguous_sessions":len(seq),"windows":vals,"historical_available_at":None,"model_admitted":False})
        last=j
    return rows

def summarize(rows):
    result={}
    for w in WINDOWS:
        valid=[x for x in rows if x["windows"][str(w)] is not None]
        latest=max((x["date"] for x in valid),default=None)
        result[str(w)]={"candidate_rows":len(valid),"valid_dates":len({x["date"] for x in valid}),
            "direction_counts":dict(Counter(x["windows"][str(w)]["relative_direction"] for x in valid)),
            "latest_valid_date":latest,"latest_valid_rows":[{"sector_label":x["sector_label"],**x["windows"][str(w)]}
                for x in valid if x["date"]==latest]}
    return result

def run(root,parent,pilot,history,supplement):
    root,parent,pilot,history,supplement=map(lambda x:Path(x).absolute(),(root,parent,pilot,history,supplement))
    require(root==parent.parent==pilot.parent==history.parent==supplement.parent and not any(
        p._is_reparse(x) or not x.is_dir() or (x/".git").exists() for x in (root,pilot,supplement,*root.parents)),"PRIVATE_SCOPE")
    r=gate(history);parent_report=a.gate(parent)
    cal,src=a.e.b.a.e.d.a.h.g.f.resolve_calendar(root,supplement)
    require([x["date"] for x in parent_report["rows"]]==list(cal) and a.plan(cal)==list(b.PILOT_DATES),"CALENDAR_PARITY")
    idx={x["date"]:a.e.c.numeric(x["taiex_metrics"]["close"]) for x in parent_report["rows"]}
    prior=b.gate(pilot,idx)
    lock=root/(b.STORE+".lock")
    with lock.open("xb") as f:f.write(b"V110C read lock\n")
    try:records=replay(root/b.STORE,cal,idx,prior,r)
    finally:lock.unlink()
    rows=integrate(cal,idx,records);summary=summarize(rows)
    require(len(rows)==4271 and [summary[str(w)]["candidate_rows"] for w in WINDOWS]==[3625,2465,725]
        and all(summary[str(w)]["latest_valid_date"]=="2022-06-30" for w in WINDOWS),"FACTOR_COUNTS")
    return {"status":"V110C_SECTOR_RELATIVE_STRENGTH_RESEARCH_COMPLETE","history_report_sha256":PARENT_SHA,
        "parent_report_sha256":a.PARENT_SHA,"pilot_report_sha256":b.PILOT_SHA,"calendar_sha256":r["calendar_sha256"],
        "calendar_supplement_directory":src,"reference_sessions":len(cal),"replayed_dates":len(records),
        "sector_candidate_rows":len(rows),"relative_factor_candidates":sum(x["candidate_rows"] for x in summary.values()),
        "summary":summary,"relative_basis":"sector price growth factor / TAIEX price growth factor - 1",
        "same_label_contiguity_not_methodology_continuity":True,"no_alias_splicing":True,"no_missing_day_fill":True,
        "overlapping_labels_not_ranked":True,"historical_sector_membership_verified":False,
        "historical_availability_verified":False,"tpex_sector_history_verified":False,"price_index_not_total_return":True,
        "approved_training_rows":0,"approved_total_return_rows":0,"model_fit_runs":0,"http_requests":0,
        "production_neon_writes":0,"line_messages_sent":0,"trade_authorized":False,"model_release":"BLOCKED","rows":rows}

def main():
    ap=argparse.ArgumentParser(description=__doc__)
    for n in ("root","parent","pilot","history","supplement","output"):ap.add_argument("--"+n,type=Path,required=True)
    x=ap.parse_args()
    require(x.output.absolute().parent==x.root.absolute() and x.output.suffix==".json"
        and not x.output.exists() and not x.output.is_symlink(),"OUTPUT_SCOPE")
    r=run(x.root,x.parent,x.pilot,x.history,x.supplement)
    p.write_json(x.output,r)
    print(json.dumps({**r,"rows":len(r["rows"])},ensure_ascii=False,indent=2,allow_nan=False));print(x.output)
if __name__=="__main__":main()
