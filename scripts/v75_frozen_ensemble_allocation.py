"""Historical-only frozen ensemble and capped allocation scenarios.
All policies are fixed; no fitting, policy selection, actual orders or live predictions.
"""
import argparse
import hashlib
import json
import math
from pathlib import Path
import numpy as np
from scripts import v74_frozen_research_models as frozen
from scripts.v72_payoff_robustness import parity
from scripts.v68_partial_position_research import position_stats,require
from scripts.v70_net_win_classification import empty_stats,summarize_group
from scripts.v51_integrated_ridge_research import cross_rank
from scripts.v51_expanded_chip_fixed_research import Panel,TOTAL,FEATURE_SHA
from scripts.v51_expanded_chip_join import run as join_run
from scripts.v51_issuer_depth import load_frozen_calendar
from scripts.v51_probability_calibration import schedule
from scripts.v51_adaptive_ridge_research import net
from scripts.v51_continuation_seed import _is_reparse,read_bounded,secret_from_key
from scripts.v51_next_lagged_chip import open_state,MAX_STATE
from scripts.v51_daily_bundle import file_meta

NAME="v74-frozen-models-20261202-162121-553.v51seed"
PIN="116f82f919912bbb5503988c2accf23eae7fe4fd0f4302045dc4b5e08237c235"
SLIPS=(10,25,50)
CAP=.05
FLOOR=.005
GROUPS=("ensemble_top10","ensemble_consensus","quadratic_nonnegative","cash")
METHODS=("equal_fixed","inverse_atr_breadth")
WINDOWS={(2025,5):37,(2026,5):36,(2025,20):11,(2026,20):10}

def selections(p):
    p=np.asarray(p,float)
    require(p.ndim==2 and p.shape[1]==3 and len(p)>=10 and np.isfinite(p).all()
            and np.all((p[:,0]>0)&(p[:,0]<1)),"SCORE_INPUT")
    score=cross_rank(p).mean(axis=1)
    order=np.argsort(-score,kind="stable")
    top=order[:math.ceil(len(p)*.10)]
    gate=(p[:,0]>=.5)&(p[:,1]>=0)&(p[:,2]>=0)
    return {"ensemble_top10":top,"ensemble_consensus":top[gate[top]],
            "quadratic_nonnegative":np.flatnonzero(p[:,2]>=0),
            "cash":np.empty(0,dtype=int)}

def weights(atr,breadth,method):
    a=np.asarray(atr,float)
    require(a.ndim==1 and np.isfinite(a).all() and np.all(a>=0) and
            math.isfinite(breadth) and 0<=breadth<=1 and method in METHODS,"WEIGHT_INPUT")
    if not len(a):
        return np.empty(0)
    budget=.5 if method=="equal_fixed" else (.25 if breadth<.4 else .5 if breadth<.6 else .75)
    raw=np.ones(len(a)) if method=="equal_fixed" else 1/np.maximum(a,FLOOR)
    # Deliberately leave capped excess in cash, never redistribute it.
    w=np.minimum(CAP,budget*raw/raw.sum())
    require(np.all(w>=0) and np.all(w<=CAP) and w.sum()<=budget+1e-12,"WEIGHT_CAP")
    return w

def outcome(y,w,slip):
    y,w=np.asarray(y,float),np.asarray(w,float)
    require(y.ndim==1 and w.shape==y.shape and np.isfinite(w).all() and
            np.all((w>=0)&(w<=CAP)) and w.sum()<=.75+1e-12
            and not np.isinf(y).any() and np.all(y[np.isfinite(y)]>-1)
            and slip in SLIPS,"OUTCOME_INPUT")
    v=np.isfinite(y)
    contribution=float(np.dot(w[v],net(y[v],slip)))
    missing=float(w[~v].sum())
    # A missing long position may lose at most its allocated initial capital
    # in this proportional-cost, unlevered scenario.
    return {"invested_fraction":float(w.sum()),"cash_fraction":1-float(w.sum()),
            "largest_weight":float(w.max()) if len(w) else 0.,
            "missing_weight":missing,"known_contribution":contribution,
            "complete_net_return":contribution if missing==0 else None,
            "total_loss_lower_scenario":contribution-missing,
            "upper_bound":contribution if missing==0 else None}

def summarize(rows):
    require(bool(rows),"NO_WINDOWS")
    complete=[r["complete_net_return"] for r in rows if r["complete_net_return"] is not None]
    lower=[r["total_loss_lower_scenario"] for r in rows]
    return {"windows":len(rows),"complete_selected_windows":len(complete),
            "active_windows":sum(r["invested_fraction"]>0 for r in rows),
            "mean_invested_fraction":float(np.mean([r["invested_fraction"] for r in rows])),
            "maximum_single_weight":max(r["largest_weight"] for r in rows),
            "mean_missing_weight":float(np.mean([r["missing_weight"] for r in rows])),
            "complete_only_mean_net":float(np.mean(complete)) if complete else None,
            "all_window_mean_lower_scenario":float(np.mean(lower)),
            "all_window_compounded_lower_scenario":float(np.prod(1+np.array(lower))-1),
            "all_window_compounded_net_if_complete":float(np.prod(1+np.array(complete))-1) if len(complete)==len(rows) else None,
            "positive_lower_scenario_windows":sum(v>0 for v in lower)}

def load_models(root,archive_key):
    path=root/NAME
    meta=file_meta(root,path,MAX_STATE+100)
    raw=read_bounded(path,MAX_STATE+100)
    require(meta["sha256"]==PIN==hashlib.sha256(raw).hexdigest(),"MODEL_ARCHIVE_PIN")
    obj=open_state(raw,frozen.key(secret_from_key(archive_key)))
    prior,hashes=frozen.parents(root)
    require(obj["source_report_sha256"]==hashes,"MODEL_PARENT_BINDING")
    frozen.verify_bundle(obj,prior)
    require(file_meta(root,path,MAX_STATE+100)==meta,"MODEL_ARCHIVE_DRIFT")
    return {(r["horizon"],r["model"]):r for r in obj["models"]},prior

def window(a,raw,models,h,old):
    require(raw.shape==(len(a),2) and np.isfinite(raw).all() and np.all(raw[:,1]>=0),"RAW_RISK")
    y=a[:,15+(5,20).index(h)]
    p=np.column_stack([frozen.score_ranked(models[h,m],a[:,:15]) for m in frozen.MODES])
    for j,m in enumerate(frozen.MODES):
        rec=old[m]
        require(rec["cohort_rows"]==len(a) and rec["cohort_missing"]==int((~np.isfinite(y)).sum()),"PARENT_COHORT")
        idx=np.argsort(-p[:,j],kind="stable")[:math.ceil(len(a)*.2)]
        parity(position_stats(y,idx,10),rec["groups"]["top_20"])
    breadth=float(np.mean(raw[:,0]>0))
    groups={}
    for g,idx in selections(p).items():
        groups[g]={"positions":{str(s):position_stats(y,idx,s) if len(idx) else empty_stats() for s in SLIPS},
                   "allocations":{m:{str(s):outcome(y[idx],weights(raw[idx,1],breadth,m),s) for s in SLIPS}
                                  for m in METHODS}}
    return {"cohort_rows":len(a),"cohort_missing":int((~np.isfinite(y)).sum()),
            "cohort_positive_20d_return_fraction":breadth,"groups":groups}

def experiment(days,raw,calendar,models,prior,year,h,lo,hi):
    indices=schedule(days,lo,hi,h)
    require(len(indices)==WINDOWS[year,h],"WINDOW_SCOPE")
    parents={m:prior[h,m,year]["window_records"] for m in frozen.MODES}
    require(all(len(v)==len(indices) for v in parents.values()),"PARENT_WINDOW_SCOPE")
    rows=[]
    for j,i in enumerate(indices):
        old={m:parents[m][j] for m in frozen.MODES}
        require(all(r["signal_date"]==calendar[i] and r["exit_date"]==calendar[i+h] for r in old.values()),"PARENT_WINDOW_DATE")
        rows.append({"signal_date":calendar[i],"exit_date":calendar[i+h],**window(days[i],raw[i],models,h,old)})
    groups={}
    for g in GROUPS:
        groups[g]={"position_statistics":{str(s):summarize_group([r["groups"][g]["positions"][str(s)] for r in rows]) for s in SLIPS},
                   "allocation_scenarios":{m:{str(s):summarize([r["groups"][g]["allocations"][m][str(s)] for r in rows]) for s in SLIPS}
                                          for m in METHODS}}
    return {"year":year,"horizon":h,"windows":len(rows),"groups":groups,"window_records":rows}

def run(root,supplement,archive_key):
    models,prior=load_models(root,archive_key)
    calendar=load_frozen_calendar(root,supplement)
    require(calendar[-1]=="2026-11-27","CALENDAR_END")
    panel=Panel(calendar)
    proof=join_run(root,calendar,archive_key,on_lag1=panel.receive)
    raw={i:np.frombuffer(v,dtype=np.float64).reshape(-1,17)[:,[1,5]].copy() for i,v in panel.groups.items()}
    days,meta=panel.finish(proof)
    require(meta["research_rows"]==TOTAL and meta["keyed_feature_sha256"]==FEATURE_SHA
            and meta["small_cohort_excluded_rows"]==0 and set(raw)==set(days),"PANEL_SCOPE")
    start=next(i for i,d in enumerate(calendar) if d.startswith("2025"))
    split=next(i for i,d in enumerate(calendar) if d.startswith("2026"))
    results=[experiment(days,raw,calendar,models,prior,year,h,lo,hi)
             for year,lo,hi in ((2025,start,split),(2026,split,len(calendar))) for h in (5,20)]
    return {"status":"V75_FROZEN_ENSEMBLE_ALLOCATION_COMPLETE",**meta,
            "frozen_model_archive_sha256":PIN,"results":results,
            "prior_top20_window_parity_checks":3*sum(r["windows"] for r in results),
            "model_fit_runs":0,"calibration_fit_runs":0,"extra_factor_count":0,
            "ensemble_equal_rank_weights":True,"single_position_cap_fraction":CAP,
            "unallocated_cash_return_assumed_zero":True,"no_redistribution_of_capped_or_missing_positions":True,
            "breadth_is_feature_eligible_cohort_not_market_index":True,
            "breadth_thresholds_fixed":[.4,.6],"inverse_atr_budget_fractions":[.25,.5,.75],
            "no_model_policy_or_threshold_selected":True,"historical_years_previously_examined":True,
            "true_prospective_holdout":False,"raw_price_not_total_return":True,
            "no_daily_nav_or_actual_portfolio_performance_claim":True,
            "actual_security_predictions_issued":0,"approved_training_rows":0,"approved_total_return_rows":0,
            "model_release":"BLOCKED","trade_authorized":False,
            "http_requests":0,"production_neon_writes":0,"line_messages_sent":0}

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
    print(json.dumps({**result,"results":[{"year":r["year"],"horizon":r["horizon"],"windows":r["windows"],
        "groups":{g:{"positions_at_10bps":v["position_statistics"]["10"],
                     "allocation_at_10bps":{m:w["10"] for m,w in v["allocation_scenarios"].items()},
                     "allocation_at_50bps":{m:w["50"] for m,w in v["allocation_scenarios"].items()}}
                  for g,v in r["groups"].items()}} for r in result["results"]]},indent=2,allow_nan=False))

if __name__=="__main__":
    main()
