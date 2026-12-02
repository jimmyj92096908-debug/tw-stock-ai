"""Offline fixed equal-weight protective allocation scenarios from V76 aggregates.
No model fits, new selections, daily NAV, executable trades or policy selection.
"""
import argparse
import json
import math
from datetime import date
from pathlib import Path
from scripts import v76_protective_path_research as v76
from scripts import v75_frozen_ensemble_allocation as v75
from scripts.v72_payoff_robustness import validate,parity
from scripts.v67_validation_research_bounds import read_local,require
from scripts.v51_expanded_chip_fixed_research import FEATURE_SHA,TOTAL
from scripts.v51_continuation_seed import _is_reparse

PARENT="v76-local-acceptance-20261202-170605-928.json"
V75_SHA="e518833637184917058220e08c45f92d064cc36ff199c50156637fcdd71bacdc"
BUDGETS=(0.,.25,.5,.75)
CAP=.05
CLASSES={"COMPLETE_NO_OBSERVED_ACTION","OBSERVED_ACTION","MISSING_PATH","MISSING_PATH_AND_EVENT"}

def allocate(row,budget):
    validate(row)
    require(budget in BUDGETS,"BUDGET")
    n,k=row["selected"],row["known"]
    w=min(CAP,budget/n) if n else 0.
    invested=w*n
    missing=w*(n-k)
    contribution=w*row["net_sum"]
    lower=contribution-missing
    require(invested<=budget+1e-12 and lower>=-budget-1e-12,"ALLOCATION_CONSERVATION")
    return {"selected":n,"known":k,"position_weight":w,"invested_fraction":invested,
            "cash_fraction":1-invested,"missing_weight":missing,
            "known_contribution":contribution,"all_unknown_total_loss_scenario":lower,
            "complete_net_return":contribution if missing==0 else None}

def sequence(rows):
    require(bool(rows),"EMPTY_WINDOWS")
    lo=[r["all_unknown_total_loss_scenario"] for r in rows]
    complete=[r["complete_net_return"] for r in rows if r["complete_net_return"] is not None]
    value=peak=1.
    drawdown=0.
    for ret in lo:
        value*=1+ret
        peak=max(peak,value)
        drawdown=max(drawdown,1-value/peak)
    return {"windows":len(rows),"complete_windows":len(complete),
            "active_windows":sum(r["invested_fraction"]>0 for r in rows),
            "mean_invested_fraction":sum(r["invested_fraction"] for r in rows)/len(rows),
            "mean_missing_weight":sum(r["missing_weight"] for r in rows)/len(rows),
            "maximum_single_weight":max(r["position_weight"] for r in rows),
            "positive_stress_windows":sum(r>0 for r in lo),
            "mean_stress_return":sum(lo)/len(lo),
            "compounded_total_loss_stress":value-1,
            "stress_path_window_boundary_drawdown":drawdown,
            "compounded_net_if_all_complete":math.prod(1+r for r in complete)-1 if len(complete)==len(rows) else None}

def validate_group(group,old,h):
    counts=group["path_classifications"]
    require(set(counts)<=CLASSES and all(type(n) is int and n>=0 for n in counts.values()),"PATH_COUNTS")
    n=sum(counts.values())
    k=counts.get("COMPLETE_NO_OBSERVED_ACTION",0)
    require(set(group["arms"])==set(v76.ARMS),"ARMS")
    for arm,r in group["arms"].items():
        require(set(r["stats"])=={str(s) for s in v76.SLIPS},"SLIPS")
        require(all(type(v) is int and v>=0 for v in r["exit_reasons"].values())
                and sum(r["exit_reasons"].values())==k
                and type(r["holding_sessions_sum"]) is int
                and k<=r["holding_sessions_sum"]<=k*h,"EXIT_COUNTS")
        if arm=="expiry":
            require(r["holding_sessions_sum"]==k*h and set(r["exit_reasons"])<={"EXPIRY"},"EXPIRY")
        for slip,t in r["stats"].items():
            validate(t)
            prior=old["positions"][slip]
            validate(prior)
            require(t["selected"]==prior["selected"]==n and t["known"]==k
                    and prior["known"]>=k,"MATCHED_DENOMINATOR")
        for a,b in zip(v76.SLIPS,v76.SLIPS[1:]):
            x,y=r["stats"][str(a)],r["stats"][str(b)]
            require(y["net_sum"]<=x["net_sum"]+1e-9 and y["wins"]<=x["wins"],"COST_MONOTONICITY")
    for slip in v76.SLIPS:
        a=group["arms"]["stop_target_adverse"]["stats"][str(slip)]
        b=group["arms"]["stop_target_favorable"]["stats"][str(slip)]
        require(a["net_sum"]<=b["net_sum"]+1e-9 and a["wins"]<=b["wins"],"ORDER_BOUND")

def experiment(e,old):
    year,h=e["year"],e["horizon"]
    require(len(e["window_records"])==len(old["window_records"])==e["windows"]==v75.WINDOWS[year,h],"WINDOW_COUNT")
    require(set(e["groups"])==set(v76.GROUPS),"GROUPS")
    previous=None
    for row,prior in zip(e["window_records"],old["window_records"],strict=True):
        a,b=(date.fromisoformat(row[k]) for k in ("signal_date","exit_date"))
        require(a.year==b.year==year and a<b and (previous is None or previous<a)
                and all(row[k]==prior[k] for k in ("signal_date","exit_date"))
                and set(row["groups"])==set(v76.GROUPS),"WINDOW_BINDING")
        previous=b
        for g in v76.GROUPS:
            validate_group(row["groups"][g],prior["groups"][g],h)
    groups={}
    for g in v76.GROUPS:
        rows=[r["groups"][g] for r in e["window_records"]]
        summary=v76.summarize(rows)
        reported=e["groups"][g]
        require(summary["path_classifications"]==reported["path_classifications"],"PARENT_COUNTS")
        for arm in v76.ARMS:
            a,b=summary["arms"][arm],reported["arms"][arm]
            require(a["exit_reasons"]==b["exit_reasons"] and a["mean_holding_sessions"]==b["mean_holding_sessions"],"PARENT_EXITS")
            for slip in v76.SLIPS:
                parity(a["stats"][str(slip)],b["stats"][str(slip)])
        scenarios={}
        for budget in BUDGETS:
            policies={}
            for arm in v76.ARMS:
                policies[arm]={}
                for slip in v76.SLIPS:
                    a=[allocate(r["arms"][arm]["stats"][str(slip)],budget) for r in rows]
                    baseline=[allocate(r["arms"]["expiry"]["stats"][str(slip)],budget) for r in rows]
                    require(all(x["missing_weight"]==y["missing_weight"] and x["position_weight"]==y["position_weight"]
                                for x,y in zip(a,baseline,strict=True)),"PAIRED_WEIGHTS")
                    policies[arm][str(slip)]={**sequence(a),
                        "mean_known_contribution_delta_vs_expiry":sum(x["known_contribution"]-y["known_contribution"]
                            for x,y in zip(a,baseline,strict=True))/len(a)}
            scenarios[str(int(budget*100))]=policies
        groups[g]={"path_classifications":summary["path_classifications"],"scenarios":scenarios}
    return {"year":year,"horizon":h,"windows":e["windows"],"groups":groups}

def run(root):
    p,digest=read_local(root,PARENT)
    old,old_digest=v76.parent(root)
    require(old_digest==V75_SHA==p["v75_local_report_sha256"],"PARENT_HASH")
    require(p["status"]=="V76_PROTECTIVE_PATH_RESEARCH_COMPLETE" and p["research_rows"]==TOTAL
            and p["research_dates"]==810 and p["keyed_feature_sha256"]==FEATURE_SHA
            and p["snapshot_sha256"]==v76.SNAPSHOT_HASH and p["observed_event_sha256"]==v76.FINAL_HASH
            and p["prior_selection_statistics_parity_checks"]==564
            and p["stop_fraction"]==.05 and p["target_fraction"]==.10
            and p["same_matched_full_paths_for_all_arms"] is True
            and p["model_fit_runs"]==p["approved_training_rows"]==p["approved_total_return_rows"]==0
            and p["model_release"]=="BLOCKED" and p["trade_authorized"] is False,"PARENT_SCOPE")
    seen=set()
    results=[]
    for e in p["results"]:
        key=e["year"],e["horizon"]
        require(key in old and key not in seen,"RESULT_SCOPE")
        seen.add(key)
        results.append(experiment(e,old[key]))
    require(seen==set(v75.WINDOWS),"RESULT_COVERAGE")
    return {"status":"V77_PROTECTIVE_ALLOCATION_RESEARCH_COMPLETE",
            "v76_local_report_sha256":digest,"v75_local_report_sha256":old_digest,
            "parent_report_not_independently_authenticated":True,
            "scenario_count":len(results)*len(v76.GROUPS)*len(BUDGETS)*len(v76.ARMS)*len(v76.SLIPS),
            "results":results,"budgets":list(BUDGETS),"single_position_cap":CAP,
            "cash_return_assumed_zero":True,"no_intrawindow_reinvestment":True,
            "unknown_positions_preserve_original_weights":True,"unknown_total_loss_stress_not_actual_loss":True,
            "drawdown_is_stress_path_at_window_boundaries_not_daily_nav":True,
            "no_actual_portfolio_performance_claim":True,"no_model_or_exit_or_budget_selected":True,
            "corporate_action_coverage_verified":False,"true_prospective_holdout":False,
            "raw_price_not_total_return":True,"model_fit_runs":0,"approved_training_rows":0,
            "approved_total_return_rows":0,"model_release":"BLOCKED","trade_authorized":False,
            "http_requests":0,"production_neon_writes":0,"line_messages_sent":0}

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--root",type=Path,required=True)
    p.add_argument("--output",type=Path,required=True)
    a=p.parse_args()
    root,out=a.root.absolute(),a.output.absolute()
    require(out.parent==root and out.suffix==".json" and not any(
        _is_reparse(x) or not x.is_dir() or (x/".git").exists() for x in (root,*root.parents)),"PRIVATE_OUTPUT_PATH")
    result=run(root)
    with out.open("x",encoding="utf-8") as f:
        json.dump(result,f,indent=2,allow_nan=False)
    # Preserve all scenarios; show the fixed 50% budget, 10/50 bps in console.
    print(json.dumps({**result,"results":[{**r,"groups":{g:{**v,"scenarios":{
        "50":{a:{s:w for s,w in slips.items() if s in ("10","50")} for a,slips in v["scenarios"]["50"].items()}}}
        for g,v in r["groups"].items()}} for r in result["results"]]},indent=2,allow_nan=False))

if __name__=="__main__":
    main()
