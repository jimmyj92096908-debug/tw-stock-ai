"""Prioritize four-source backfill by frozen baseline feature dates, not outcomes.

Keep V88 request, storage, locking and immutable evidence controls.
The V91 aggregate report is a local planning input, not publication-time proof.
"""
import argparse
from collections import Counter
from datetime import date,datetime,timezone
import hashlib
import json
from pathlib import Path
import time
from scripts import v91_exact_24_factor_overlap as overlap
from scripts import v89_credit_history_quality as quality
from scripts.v51_continuation_seed import _is_reparse,secret_from_key
from scripts.v67_validation_research_bounds import require

V88=quality.v88
PARENT="v91-overlap-20261203-135522-195.json"
PARENT_V90="730e72f64f488cb0fe751376adecde108ea28576d5e4cde415b12c3a995c54fa"
BASE_YEAR={"2021":0,"2022":1081,"2023":174981,"2024":259558,"2025":274114,"2026":295330}
WINDOW=10
BUDGET=40
COOLDOWN=60

def target_days(report,cal):
    require(report["status"]=="V91_EXACT_24_FACTOR_OVERLAP_COMPLETE"
            and report["keyed_feature_sha256"]==overlap.FEATURE_SHA
            and report["v90_report_sha256"]==PARENT_V90
            and report["research_rows"]==overlap.TOTAL
            and report["research_dates"]==810
            and report["complete24_signal_dates"]==4
            and report["totals"]["complete24"]==3570
            and report["approved_training_rows"]==0 and report["model_release"]=="BLOCKED"
            and report["trade_authorized"] is False,"V91_SCOPE")
    prev=dict(zip(cal[1:],cal))
    counts=Counter()
    years=Counter()
    seen=set()
    for row in report["daily"]:
        d,m,n=row["date"],row["market"],row["base15"]
        require(d in cal and m in V88.MARKETS and (d,m) not in seen
                and type(n) is int and 0<=n<=(901 if m=="twse" else 528),"V91_DAILY_SCOPE")
        seen.add((d,m))
        if n:
            require(d in prev,"BASELINE_LAG")
            counts[d]+=n
            years[d[:4]]+=n
    require(len(counts)==810 and sum(counts.values())==overlap.TOTAL
            and all(years[y]==n for y,n in BASE_YEAR.items()),"V91_BASE_CONSERVATION")
    return {prev[d]:(d,n) for d,n in sorted(counts.items())}

def complete(d,done):
    return all((d,m,k) in done for m in V88.MARKETS for k in V88.KINDS)

def choose_window(cal,targets,done,year):
    best=None
    for i in range(len(cal)):
        ds=cal[i:i+WINDOW]
        if not ds:
            continue
        # Use contiguous dates so V88's adjacency diagnostics stay valid.
        missing=[d for d in ds if not complete(d,done)]
        pending=sum((d,m,k) not in done for d in ds for m in V88.MARKETS for k in V88.KINDS)
        gain=[targets[d][1] for d in missing if d in targets and targets[d][0][:4]==year]
        if not gain or not 0<pending<=BUDGET:
            continue
        if any(d in targets and targets[d][0][:4]!=year for d in missing):
            continue
        # Maximize missing baseline dates, then feature-row potential,
        # then minimize official requests. Earliest date breaks ties.
        score=(len(gain),sum(gain),-pending,-i)
        if best is None or score>best[0]:
            best=(score,{"year":year,"start":ds[0],"end":ds[-1],
                         "potential_new_overlap_signal_dates":len(gain),
                         "potential_baseline_rows":sum(gain),"pending_requests":pending})
    return None if best is None else best[1]

def coverage(cal,targets,done):
    covered={d for d in targets if complete(d,done)}
    by=Counter(targets[d][0][:4] for d in covered)
    return {"complete_source_days":sum(complete(d,done) for d in cal),
            "authenticated_sources":len(done),"overlap_source_dates":len(covered),
            "potential_baseline_rows":sum(targets[d][1] for d in covered),
            "overlap_source_dates_by_signal_year":dict(sorted(by.items()))}

def run(root,supplement,secret,out):
    cal=list(V88.load_frozen_calendar(root,supplement))
    require(len(cal)==1216 and cal==sorted(set(cal))
            and datetime.now(V88.v84.credit.TW).date()>date.fromisoformat(cal[-1]),"CALENDAR")
    raw=V88.v85.safe_read(root/PARENT,4*1024**2)
    targets=target_days(json.loads(raw),cal)
    roster=V88.roster_from_archive(root,secret)
    require(len(roster)==1429 and sum(m=="twse" for m in roster.values())==901
            and not {"1589","1808"}&set(roster),"ROSTER")
    known=V88.seeds(root,secret,roster)
    key=V88.key_for(secret)
    store=root/V88.STORE
    require(store.is_dir() and not _is_reparse(store),"STORE")
    lock=store/"RUN_LOCK"
    lock.mkdir(exist_ok=False)
    try:
        done=quality.inventory(store,cal,known)
        for j in sorted(done-set(known)):
            V88.load_job(store/"-".join(j),j,key,roster)
        before=coverage(cal,targets,done)
        print("V92 VERIFIED BEFORE",json.dumps(before),flush=True)
        current=before["overlap_source_dates_by_signal_year"]
        evaluation=min(("2025","2026"),key=lambda y:(current.get(y,0),y))
        years=("2023","2024",evaluation)
        batches=[]
        attempts=0
        failure=None
        for year in years:
            win=choose_window(cal,targets,done,year)
            if win is None:
                continue
            jobs=V88.plan(cal,win["start"],win["end"])
            require(sum(j not in done for j in jobs)==win["pending_requests"],"PLAN_PARITY")
            if attempts:
                time.sleep(COOLDOWN)
            print("V92 TARGET",json.dumps(win),flush=True)
            result=V88.execute(store,jobs,BUDGET,known,roster,key)
            attempts+=result["http_request_attempts"]
            require(attempts<=120,"TOTAL_BUDGET")
            batch_path=root/(out.stem+"-"+year+".json")
            V88.v84.write_json(batch_path,result)
            for b in result["batches"]:
                j=tuple(b["job"])
                require(j in jobs,"REPORT_JOB")
                done.add(j)
            batches.append({**win,"status":result["status"],"http_requests":result["http_request_attempts"],
                            "report_file":batch_path.name,"after":coverage(cal,targets,done)})
            if result["status"]!="V88_HISTORY_WINDOW_COMPLETE":
                failure=result["first_failure"] or {"error_code":"WINDOW_INCOMPLETE"}
                break
        after=coverage(cal,targets,done)
        result={"status":"V92_OVERLAP_PRIORITY_BACKFILL_BLOCKED" if failure else "V92_OVERLAP_PRIORITY_BACKFILL_COMPLETE",
                "v91_local_report_sha256":hashlib.sha256(raw).hexdigest(),
                "parent_report_not_independently_authenticated":True,
                "target_baseline_signal_dates":len(targets),"before":before,"after":after,
                "new_complete_source_days":after["complete_source_days"]-before["complete_source_days"],
                "new_overlap_source_dates":after["overlap_source_dates"]-before["overlap_source_dates"],
                "complete_source_day_coverage_pct":round(after["complete_source_days"]/len(cal)*100,6),
                "batches":batches,"first_failure":failure,"http_request_attempts":attempts,
                "request_cap":120,"store_bytes":V88.usage(store),"store_cap_bytes":V88.MAX_STORE,
                "overlap_potential_not_measured_complete24":True,"no_label_based_date_selection":True,
                "historical_publication_time_verified":False,"target_dates_roster_verified":False,
                "historical_five_year_coverage_verified":False,"approved_training_rows":0,
                "approved_total_return_rows":0,"model_fit_runs":0,"actual_predictions_issued":0,
                "model_release":"BLOCKED","trade_authorized":False,"production_neon_writes":0,"line_messages_sent":0}
        V88.v84.write_json(out,result)
        return result
    finally:
        lock.rmdir()

def main():
    p=argparse.ArgumentParser(description=__doc__)
    for n in ("root","calendar-supplement","vault","output"):
        p.add_argument("--"+n,type=Path,required=True)
    a=p.parse_args()
    root,out=a.root.absolute(),a.output.absolute()
    require(out.parent==root and out.name.startswith("v92-priority-") and out.suffix==".json"
            and not out.exists() and not out.is_symlink()
            and not any(_is_reparse(x) or not x.is_dir() or (x/".git").exists() for x in (root,*root.parents)),"PRIVATE_OUTPUT")
    from scripts.twse_archive_key_vault import load_archive_key_hex
    secret=secret_from_key(load_archive_key_hex(a.vault))
    try:
        result=run(root,a.calendar_supplement.absolute(),secret,out)
    finally:
        del secret
    print(json.dumps(result,indent=2,ensure_ascii=False,allow_nan=False))
    print(out)
    if result["first_failure"] is not None:
        raise SystemExit(2)

if __name__=="__main__":
    main()
