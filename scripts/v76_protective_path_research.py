"""Frozen-selection OHLC protective-exit scenarios, not executable orders.
Known action candidates and incomplete full paths stay unknown in every arm.
Daily OHLC cannot establish intraday ordering or liquidity at a trigger.
"""
import argparse
from collections import Counter,defaultdict
import json
from pathlib import Path
import numpy as np
from scripts import v75_frozen_ensemble_allocation as v75
from scripts import v74_frozen_research_models as frozen
from scripts.v67_validation_research_bounds import read_local
from scripts.v68_partial_position_research import position_stats,require
from scripts.v70_net_win_classification import empty_stats,summarize_group
from scripts.v72_payoff_robustness import parity
from scripts.v51_expanded_chip_fixed_research import Panel,TOTAL,FEATURE_SHA
from scripts.v51_expanded_chip_join import run as join_run
from scripts.v51_issuer_depth import load_frozen_calendar
from scripts.v51_probability_calibration import schedule
from scripts.v51_expanded_cash_evidence import frozen_events,FINAL_HASH
from scripts.v51_research_snapshot import verify,NAME,BASELINE
from scripts.v51_technical_research import SNAPSHOT_HASH
from scripts.v62_validation_endpoint_research import valid_bar
from scripts.v51_continuation_seed import _is_reparse

PARENT="v75-local-acceptance-20261202-163246-344.json"
GROUPS=("ensemble_top10","quadratic_nonnegative")
ARMS=("expiry","stop_only","target_only","stop_target_adverse","stop_target_favorable")
SLIPS=(10,25,50)

def simulate(path,arm):
    require(arm in ARMS and len(path) in (5,20) and all(valid_bar(b) for b in path),"PATH_INPUT")
    entry=path[0][0]
    stop=arm in ("stop_only","stop_target_adverse","stop_target_favorable")
    target=arm in ("target_only","stop_target_adverse","stop_target_favorable")
    # Compare integer scaled prices exactly against fractional barriers.
    for j,(o,hi,lo,c,vol) in enumerate(path):
        if stop and 100*o<=95*entry:
            return o/entry-1,"STOP_OPEN_GAP",j+1
        if target and 100*o>=110*entry:
            return o/entry-1,"TARGET_OPEN_GAP",j+1
        s=stop and 100*lo<=95*entry
        t=target and 100*hi>=110*entry
        if s and t:
            return ((.10,"BOTH_TARGET_FIRST",j+1) if arm=="stop_target_favorable"
                    else (-.05,"BOTH_STOP_FIRST",j+1))
        if s:
            return -.05,"STOP_TOUCH",j+1
        if t:
            return .10,"TARGET_TOUCH",j+1
    return path[-1][3]/entry-1,"EXPIRY",len(path)

def assess(path,observed_event,y):
    require(not np.isinf(y),"LABEL_INPUT")
    good=all(valid_bar(b) for b in path)
    require(good==bool(np.isfinite(y)),"RAW_LABEL_AVAILABILITY")
    if good:
        require(abs(path[-1][3]/path[0][0]-1-y)<=1e-12,"RAW_LABEL_PARITY")
    if not good or observed_event:
        return "MISSING_PATH_AND_EVENT" if not good and observed_event else (
            "MISSING_PATH" if not good else "OBSERVED_ACTION"),None
    return "COMPLETE_NO_OBSERVED_ACTION",{a:simulate(path,a) for a in ARMS}

def stats(y,slip):
    return position_stats(y,np.arange(len(y)),slip) if len(y) else empty_stats()

def parent(root):
    p,d=read_local(root,PARENT)
    require(p["status"]=="V75_FROZEN_ENSEMBLE_ALLOCATION_COMPLETE" and
            p["research_rows"]==TOTAL and p["research_dates"]==810 and
            p["keyed_feature_sha256"]==FEATURE_SHA and p["frozen_model_archive_sha256"]==v75.PIN and
            p["prior_top20_window_parity_checks"]==282 and p["model_fit_runs"]==0 and
            p["approved_training_rows"]==p["approved_total_return_rows"]==0 and
            p["model_release"]=="BLOCKED" and p["trade_authorized"] is False,"PARENT_SCOPE")
    r={(e["year"],e["horizon"]):e for e in p["results"]}
    require(len(p["results"])==4 and set(r)==set(v75.WINDOWS),"PARENT_RESULTS")
    return r,d

def replay_window(a,ids,calendar,i,h,models,old):
    require(len(ids)==len(a) and len(set(ids))==len(ids),"IDENTITY_ALIGNMENT")
    y=a[:,15+(5,20).index(h)]
    p=np.column_stack([frozen.score_ranked(models[h,m],a[:,:15]) for m in frozen.MODES])
    require(old["signal_date"]==calendar[i] and old["exit_date"]==calendar[i+h] and
            old["cohort_rows"]==len(a) and old["cohort_missing"]==int((~np.isfinite(y)).sum()),"WINDOW_PARITY")
    selections=v75.selections(p)
    groups={}
    for g in GROUPS:
        idx=selections[g]
        for slip in SLIPS:
            parity(stats(y[idx],slip),old["groups"][g]["positions"][str(slip)])
        groups[g]=[(ids[k],float(y[k])) for k in idx]
    return groups

def examine(selected,bars,events,dates):
    classifications=Counter()
    reasons={a:Counter() for a in ARMS}
    held={a:[] for a in ARMS}
    ys={a:[] for a in ARMS}
    for ident,y in selected:
        path=[bars.get((*ident,d)) for d in dates]
        blocked=any(d in events.get(ident,set()) for d in dates)
        status,result=assess(path,blocked,y)
        classifications[status]+=1
        if result is None:
            for a in ARMS:
                ys[a].append(np.nan)
        else:
            require(result["stop_target_adverse"][0]<=result["stop_target_favorable"][0],"ORDER_BOUND")
            for a,(ret,reason,n) in result.items():
                ys[a].append(ret)
                reasons[a][reason]+=1
                held[a].append(n)
    known=classifications["COMPLETE_NO_OBSERVED_ACTION"]
    require(sum(classifications.values())==len(selected),"PATH_CONSERVATION")
    out={}
    for a in ARMS:
        require(sum(reasons[a].values())==known,"EXIT_CONSERVATION")
        out[a]={"stats":{str(s):stats(ys[a],s) for s in SLIPS},
                "exit_reasons":dict(reasons[a]),"holding_sessions_sum":sum(held[a])}
    return {"path_classifications":dict(classifications),"arms":out}

def summarize(rows):
    counts=Counter()
    for row in rows:
        counts.update(row["path_classifications"])
    out={}
    for a in ARMS:
        reasons=Counter()
        for row in rows:
            reasons.update(row["arms"][a]["exit_reasons"])
        n=sum(reasons.values())
        out[a]={"stats":{str(s):summarize_group([row["arms"][a]["stats"][str(s)] for row in rows]) for s in SLIPS},
                "exit_reasons":dict(reasons),
                "mean_holding_sessions":sum(row["arms"][a]["holding_sessions_sum"] for row in rows)/n if n else None}
    return {"path_classifications":dict(counts),"arms":out}

def run(root,supplement,archive_key):
    prior,digest=parent(root)
    models,_=v75.load_models(root,archive_key)
    calendar=load_frozen_calendar(root,supplement)
    require(calendar[-1]=="2026-11-27","CALENDAR_END")
    panel=Panel(calendar)
    ids=defaultdict(list)
    def receive(m,s,d,source,x,y):
        panel.receive(m,s,d,source,x,y)
        if d>="2025-01-01":
            ids[panel.index[d]].append((m,s))
    proof=join_run(root,calendar,archive_key,on_lag1=receive)
    days,meta=panel.finish(proof)
    require(meta["research_rows"]==TOTAL and meta["keyed_feature_sha256"]==FEATURE_SHA
            and meta["small_cohort_excluded_rows"]==0,"PANEL_SCOPE")
    start=next(i for i,d in enumerate(calendar) if d.startswith("2025"))
    split=next(i for i,d in enumerate(calendar) if d.startswith("2026"))
    plans={}
    wanted=set()
    for year,lo,hi in ((2025,start,split),(2026,split,len(calendar))):
        for h in (5,20):
            ii=schedule(days,lo,hi,h)
            old=prior[year,h]["window_records"]
            require(len(ii)==len(old)==v75.WINDOWS[year,h],"SCHEDULE_SCOPE")
            records=[]
            for i,r in zip(ii,old,strict=True):
                groups=replay_window(days[i],ids[i],calendar,i,h,models,r)
                dates=calendar[i+1:i+h+1]
                for positions in groups.values():
                    wanted.update((*ident,d) for ident,y in positions for d in dates)
                records.append((i,dates,groups))
            plans[year,h]=records
    del panel,days,ids
    identities,_=frozen_events(root,calendar)
    events=defaultdict(set)
    for m,s,d,k in identities:
        events[m,s].add(d)
    bars={}
    def receive_bar(row):
        m,s,d,sig=row
        k=m,s,d
        if k in wanted:
            require(k not in bars,"DUPLICATE_BAR")
            bars[k]=tuple(map(int,sig.split(",")))
    footer=verify(root/NAME,archive_key,calendar,BASELINE,on_row=receive_bar)
    require(footer["rows_sha256"]==SNAPSHOT_HASH,"PRICE_PIN")
    results=[]
    for (year,h),plan in plans.items():
        rows=[]
        for i,dates,groups in plan:
            rows.append({"signal_date":calendar[i],"exit_date":calendar[i+h],
                         "groups":{g:examine(groups[g],bars,events,dates) for g in GROUPS}})
        results.append({"year":year,"horizon":h,"windows":len(rows),
                        "groups":{g:summarize([r["groups"][g] for r in rows]) for g in GROUPS},
                        "window_records":rows})
    return {"status":"V76_PROTECTIVE_PATH_RESEARCH_COMPLETE",**meta,
            "v75_local_report_sha256":digest,"parent_report_not_independently_authenticated":True,
            "snapshot_sha256":SNAPSHOT_HASH,"observed_event_sha256":FINAL_HASH,
            "unique_requested_security_sessions":len(wanted),"matched_snapshot_sessions":len(bars),
            "prior_selection_statistics_parity_checks":sum(len(p) for p in plans.values())*len(GROUPS)*len(SLIPS),
            "stop_fraction":.05,"target_fraction":.10,"results":results,
            "same_matched_full_paths_for_all_arms":True,"future_event_quarantine_is_retrospective_not_signal_filter":True,
            "no_observed_action_not_proof_of_no_action":True,"corporate_action_coverage_verified":False,
            "barrier_touch_not_verified_fill":True,"both_touch_order_unknown":True,
            "no_tick_size_or_limit_lock_or_liquidity_execution_model":True,
            "raw_price_not_total_return":True,"historical_years_previously_examined":True,
            "true_prospective_holdout":False,"no_model_or_exit_rule_selected":True,
            "no_portfolio_performance_claim":True,"model_fit_runs":0,"approved_training_rows":0,
            "approved_total_return_rows":0,"actual_security_predictions_issued":0,
            "model_release":"BLOCKED","trade_authorized":False,"http_requests":0,
            "production_neon_writes":0,"line_messages_sent":0}

def main():
    p=argparse.ArgumentParser(description=__doc__)
    for n in ("root","calendar-supplement","vault","output"):
        p.add_argument("--"+n,type=Path,required=True)
    a=p.parse_args()
    root,out=a.root.absolute(),a.output.absolute()
    require(out.parent==root and out.suffix==".json" and not any(
        _is_reparse(x) or not x.is_dir() or (x/".git").exists() for x in (root,*root.parents)),"PRIVATE_OUTPUT_PATH")
    from scripts.twse_archive_key_vault import load_archive_key_hex
    k=load_archive_key_hex(a.vault)
    try:
        result=run(root,a.calendar_supplement.absolute(),k)
    finally:
        del k
    with out.open("x",encoding="utf-8") as f:
        json.dump(result,f,indent=2,allow_nan=False)
    print(json.dumps({**result,"results":[{k:v for k,v in r.items() if k!="window_records"}
                     for r in result["results"]]},indent=2,allow_nan=False))

if __name__=="__main__":
    main()
