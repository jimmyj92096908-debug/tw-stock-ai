"""Offline robustness audit of V71 fixed selections using saved window aggregates.
No retraining, threshold selection, prediction, or actual portfolio claims.
"""
import argparse
import json
import math
from pathlib import Path
from datetime import date
from scripts.v67_validation_research_bounds import read_local, require
from scripts.v70_net_win_classification import summarize_group
from scripts.v51_adaptive_ridge_research import net
from scripts.v51_expanded_chip_fixed_research import FEATURE_SHA,TOTAL
from scripts.v51_continuation_seed import _is_reparse

PARENT="v71-local-acceptance-20261202-160305-844.json"
MODES=("linear15","quadratic135")
GROUPS=("top_5","top_10","top_20","net_ge_0pct","net_ge_1pct","net_ge_2pct")
SLIPS=(0,10,25,50)
COUNTS=("selected","known","missing","wins","losses","zero")
AMOUNTS=("gain_sum","loss_abs_sum","net_sum")
WINDOWS={(2025,5):37,(2026,5):36,(2025,20):11,(2026,20):10}

def validate(row):
    require(set(row)==set(COUNTS+AMOUNTS),"STATS_SCHEMA")
    require(all(type(row[k]) is int and row[k]>=0 for k in COUNTS),"STATS_COUNTS")
    require(row["known"]+row["missing"]==row["selected"] and
            row["wins"]+row["losses"]+row["zero"]==row["known"],"STATS_CONSERVATION")
    require(all(type(row[k]) in (int,float) and math.isfinite(row[k]) for k in AMOUNTS)
            and row["gain_sum"]>=0 and 0<=row["loss_abs_sum"]<=row["losses"]
            and (row["gain_sum"]>0)==(row["wins"]>0)
            and (row["loss_abs_sum"]>0)==(row["losses"]>0)
            and math.isclose(row["gain_sum"]-row["loss_abs_sum"],row["net_sum"],
                             rel_tol=1e-9,abs_tol=1e-9),"STATS_AMOUNTS")

def parity(a,b):
    require(set(a)==set(b),"PARENT_SUMMARY_KEYS")
    for k,v in a.items():
        z=b[k]
        if v is None or type(v) is int:
            require(type(v) is type(z) and v==z,"PARENT_SUMMARY:"+k)
        else:
            require(type(z) in (int,float) and math.isclose(v,z,rel_tol=1e-9,abs_tol=1e-9),
                    "PARENT_SUMMARY:"+k)

def stress_mean(total,n,slip):
    require(slip in SLIPS and n>=0 and math.isfinite(total),"STRESS_INPUT")
    if not n:
        return None
    # 1+r_s = (1+r_10)*cost_multiplier_s/cost_multiplier_10.
    # This preserves the sum exactly, but cannot recover individual signs or PF.
    ratio=(1+float(net(0.,slip)))/(1+float(net(0.,10)))
    return ratio*(1+total/n)-1

def robustness(rows):
    require(bool(rows),"WINDOW_EMPTY")
    for r in rows:
        validate(r)
    summary=summarize_group(rows)
    n,k,total=(summary[x] for x in ("selected","known","net_sum"))
    active=[r for r in rows if r["known"]]
    positive=[r["net_sum"] for r in active if r["net_sum"]>0]
    loo=[(total-r["net_sum"])/(k-r["known"]) for r in active if k>r["known"]]
    cost=[]
    for slip in SLIPS:
        mean=stress_mean(total,k,slip)
        lower=(mean*k-(n-k))/n if n and k else -1. if n else None
        cost.append({"slippage_bps_per_side":slip,"known_mean_net":mean,
                     "all_selected_mean_total_loss_lower_bound":lower,
                     "win_rate_and_profit_factor_not_reconstructed":True})
    return {**summary,"known_outcome_windows":len(active),
            "positive_known_mean_windows":len(positive),
            "negative_known_mean_windows":sum(r["net_sum"]<0 for r in active),
            "zero_known_mean_windows":sum(r["net_sum"]==0 for r in active),
            "equal_window_known_mean":sum(r["net_sum"]/r["known"] for r in active)/len(active) if active else None,
            "largest_positive_window_share_of_positive_window_net_sums":max(positive)/sum(positive) if positive else None,
            "leave_one_active_window_out_min_mean":min(loo) if loo else None,
            "leave_one_active_window_out_max_mean":max(loo) if loo else None,
            "leave_one_active_window_out_positive_count":sum(v>0 for v in loo),
            "leave_one_active_window_out_count":len(loo),
            "cost_sensitivity":cost}

def run(root):
    p,digest=read_local(root,PARENT)
    require(p["status"]=="V71_COST_AWARE_PAYOFF_RESEARCH_COMPLETE"
            and p["research_rows"]==TOTAL and p["research_dates"]==810
            and p["keyed_feature_sha256"]==FEATURE_SHA and p["training_cutoff"]=="2024-07-01"
            and p["target"]=="unclipped raw price proportional net return at 10 bps per side"
            and p["model_release"]=="BLOCKED" and p["trade_authorized"] is False
            and p["approved_training_rows"]==p["approved_total_return_rows"]==0,"PARENT_SCOPE")
    seen=set()
    dates={}
    out=[]
    for e in p["results"]:
        y,h,m=(e[k] for k in ("year","horizon","model"))
        require((y,h) in WINDOWS and m in MODES and (y,h,m) not in seen,"MODEL_SCOPE")
        seen.add((y,h,m))
        records=e["window_records"]
        require(len(records)==e["scheduled_windows"]==WINDOWS[y,h]
                and set(e["groups"])==set(GROUPS),"WINDOW_SCOPE")
        keys=[]
        prev=None
        for row in records:
            a,b=(date.fromisoformat(row[k]) for k in ("signal_date","exit_date"))
            require(a.year==b.year==y and a<b and (prev is None or prev<a),"WINDOW_CHRONOLOGY")
            prev=b
            c,miss=row["cohort_rows"],row["cohort_missing"]
            require(type(c) is int and type(miss) is int and 0<=miss<=c and c>=10
                    and set(row["groups"])==set(GROUPS),"COHORT_SCOPE")
            keys.append((a.isoformat(),b.isoformat(),c,miss))
            for g,r in row["groups"].items():
                validate(r)
                require(r["selected"]<=c and r["missing"]<=miss and r["known"]<=c-miss,"GROUP_SCOPE")
                if g.startswith("top_"):
                    require(r["selected"]==math.ceil(c*int(g[4:])/100),"TOP_SCOPE")
            require(row["groups"]["net_ge_2pct"]["selected"]<=row["groups"]["net_ge_1pct"]["selected"]
                    <=row["groups"]["net_ge_0pct"]["selected"],"THRESHOLD_NESTING")
        if (y,h) in dates:
            require(keys==dates[y,h],"MODEL_COHORT_PARITY")
        else:
            dates[y,h]=keys
        summaries={}
        for g in GROUPS:
            rows=[r["groups"][g] for r in records]
            parity(summarize_group(rows),e["groups"][g])
            summaries[g]=robustness(rows)
        out.append({"year":y,"horizon":h,"model":m,"groups":summaries})
    require(seen=={(y,h,m) for y,h in WINDOWS for m in MODES},"MODEL_COVERAGE")
    return {"status":"V72_PAYOFF_ROBUSTNESS_COMPLETE","parent_sha256":digest,
            "parent_local_report_not_independently_authenticated":True,"results":out,
            "model_fit_runs":0,"no_model_or_threshold_selected":True,
            "window_dependence_not_independent_stock_samples":True,
            "leave_one_window_out_not_confidence_interval":True,
            "stock_identity_concentration_not_available":True,
            "cost_stress_fixed_selection_not_new_cost_optimized_model":True,
            "raw_price_not_total_return":True,"no_portfolio_performance_claim":True,
            "historical_years_previously_examined":True,"true_prospective_holdout":False,
            "approved_training_rows":0,"approved_total_return_rows":0,
            "model_release":"BLOCKED","trade_authorized":False,
            "http_requests":0,"production_neon_writes":0,"line_messages_sent":0}

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--root",type=Path,required=True)
    p.add_argument("--output",type=Path,required=True)
    a=p.parse_args()
    root,out=a.root.absolute(),a.output.absolute()
    require(out.parent==root and out.suffix==".json"
            and not any(_is_reparse(x) or not x.is_dir() or (x/".git").exists()
                        for x in (root,*root.parents)),"PRIVATE_OUTPUT_PATH")
    result=run(root)
    with out.open("x",encoding="utf-8") as f:
        json.dump(result,f,ensure_ascii=False,indent=2,allow_nan=False)
    # Keep all 48 groups in private report; display the fixed 20-day thresholds.
    print(json.dumps({**result,"results":[{**e,"groups":{g:v for g,v in e["groups"].items()
            if g.startswith("net_ge_")}} for e in result["results"] if e["horizon"]==20]},
            indent=2,allow_nan=False))

if __name__=="__main__":
    main()
