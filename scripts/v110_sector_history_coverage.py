"""V110E: offline, expandable sector-history coverage and rotation research."""
import argparse
from collections import Counter
import json
from pathlib import Path
from scripts import v110_sector_rotation_research as d

c=d.c
b=c.b
a=c.a
p=c.p
require=p.require

def coverage(cal,records):
    require(list(cal)==sorted(set(cal)) and set(records)<=set(cal),"CALENDAR")
    missing=[day for day in cal if day not in records]
    prefix=0
    for day in cal:
        if day not in records:break
        prefix+=1
    runs=[];start=None
    for j,day in enumerate(cal):
        if day in records:
            if start is None:start=j
        elif start is not None:
            runs.append((start,j-1));start=None
    if start is not None:runs.append((start,len(cal)-1))
    return {"reference_sessions":len(cal),"matched_dates":len(records),
        "missing_dates":missing,"remaining_dates":len(missing),
        "contiguous_matched_prefix_sessions":prefix,
        "longest_contiguous_sessions":max((y-x+1 for x,y in runs),default=0),
        "latest_matched_date":max(records,default=None),
        "matched_runs":[{"start":cal[x],"end":cal[y],"sessions":y-x+1} for x,y in runs]}

def analyze(cal,idx,records):
    report=coverage(cal,records)
    relative=c.integrate(cal,idx,records)
    rows=d.integrate(cal,relative)
    ranked=[r for r in rows if r["equal_weight_rank_score"] is not None]
    latest=max((r["date"] for r in ranked),default=None)
    return {**report,"sector_candidate_rows":len(rows),"relative_summary":c.summarize(relative),
        "ranked_rows":len(ranked),"ranked_dates":len({r["date"] for r in ranked}),
        "state_counts":dict(Counter(r["state"] for r in rows)),
        "rank_change_rows":sum(r["rank_score_change_5_sessions"] is not None for r in rows),
        "latest_rank_date":latest,"latest_ranks":sorted((r for r in ranked if r["date"]==latest),
            key=lambda r:(-r["equal_weight_rank_score"],r["sector_label"]))}

def run(root,parent,pilot,history,supplement):
    root,parent,pilot,history,supplement=map(lambda x:Path(x).absolute(),(root,parent,pilot,history,supplement))
    require(root==parent.parent==pilot.parent==history.parent==supplement.parent
        and not any(p._is_reparse(x) or not x.is_dir() or (x/".git").exists()
            for x in (root,pilot,supplement,*root.parents)),"PRIVATE_SCOPE")
    baseline=c.gate(history);source=a.gate(parent)
    cal,src=a.e.b.a.e.d.a.h.g.f.resolve_calendar(root,supplement)
    require([x["date"] for x in source["rows"]]==list(cal) and a.plan(cal)==list(b.PILOT_DATES),"CALENDAR_PARITY")
    idx={x["date"]:a.e.c.numeric(x["taiex_metrics"]["close"]) for x in source["rows"]}
    prior=b.gate(pilot,idx);store=root/b.STORE
    lock=root/(b.STORE+".lock")
    with lock.open("xb") as f:f.write(b"V110E read lock\n")
    try:
        records=c.replay(store,cal,idx,prior,baseline)
        old=analyze(cal,idx,records)
        require(old["matched_dates"]==147 and old["sector_candidate_rows"]==4271
            and old["ranked_rows"]==700 and old["ranked_dates"]==25 and old["rank_change_rows"]==560
            and old["latest_rank_date"]=="2022-06-30","V110D_BASELINE_PARITY")
        scan=b.batch(store,cal,idx,prior,0)
        require(scan["http_request_attempts"]==scan["new_saved_dates"]==0,"OFFLINE_ONLY")
        manifest=scan["manifest"]
        pinned={r["date"]:r for r in baseline["manifest"]}
        require(all(pinned[r["date"]]==r for r in manifest if r["date"] in pinned)
            and set(pinned)<={r["date"] for r in manifest},"BASELINE_MANIFEST_PARITY")
        for r in manifest:
            day=r["date"]
            if day in records or r["status"]!=b.GOOD:continue
            rec,x=b.read_job(store/day,day,idx[day])
            require(x["status"]==b.GOOD and rec["sha256"]==r["sha256"]
                and rec["bytes"]==r["bytes"] and len(x["sector_closes"])==r["sector_count"],"MANIFEST_PARITY")
            records[day]={k:a.e.c.numeric(v) for k,v in x["sector_closes"].items()}
        result=analyze(cal,idx,records)
        require(result["matched_dates"]==scan["matched_dates"]
            and result["remaining_dates"]==scan["remaining_dates"]
            and result["sector_candidate_rows"]==scan["sector_candidate_rows"]
            and result["contiguous_matched_prefix_sessions"]==scan["contiguous_matched_prefix_sessions"],"COVERAGE_PARITY")
        require(result["ranked_rows"]>=old["ranked_rows"],"RANK_REGRESSION")
    finally:lock.unlink()
    return {"status":"V110E_SOURCE_REVIEW" if scan["stop_reason"] else "V110E_COVERAGE_RESEARCH_COMPLETE",
        "baseline_history_sha256":c.PARENT_SHA,"parent_report_sha256":a.PARENT_SHA,
        "pilot_report_sha256":b.PILOT_SHA,"calendar_sha256":source["calendar_sha256"],
        "calendar_supplement_directory":src,"baseline_matched_dates":147,
        "added_matched_dates":result["matched_dates"]-147,"baseline_ranked_dates":25,
        **result,"cache_bytes":scan["cache_bytes"],"saved_dates":scan["saved_dates"],
        "source_review_dates":[r["date"] for r in manifest if r["status"]!=b.GOOD],
        "stop_reason":scan["stop_reason"],"manifest":manifest,
        "historical_sector_membership_verified":False,"historical_availability_verified":False,
        "tpex_sector_history_verified":False,"peer_overlap_not_certified":True,
        "price_index_not_total_return":True,"approved_training_rows":0,"approved_total_return_rows":0,
        "model_fit_runs":0,"http_requests":0,"production_neon_writes":0,"line_messages_sent":0,
        "trade_authorized":False,"model_release":"BLOCKED"}

def main():
    ap=argparse.ArgumentParser(description=__doc__)
    for n in ("root","parent","pilot","history","supplement","output"):
        ap.add_argument("--"+n,type=Path,required=True)
    x=ap.parse_args()
    require(x.output.absolute().parent==x.root.absolute() and x.output.suffix==".json"
        and not x.output.exists() and not x.output.is_symlink(),"OUTPUT_SCOPE")
    r=run(x.root,x.parent,x.pilot,x.history,x.supplement)
    p.write_json(x.output,r)
    print(json.dumps({k:v for k,v in r.items() if k not in ("manifest","missing_dates","relative_summary","latest_ranks","matched_runs")},ensure_ascii=False,indent=2,allow_nan=False))
    print(x.output)
if __name__=="__main__":main()
