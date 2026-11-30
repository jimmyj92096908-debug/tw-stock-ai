"""Factor attribution and retrospective abstention gate; no trading or release."""
import argparse
from collections import Counter
import json
import math
from pathlib import Path
import numpy as np
from scripts.v51_paired_ridge_research import load_cohort,ic,HORIZONS,RAW_HASH,ADJ_HASH
from scripts.v51_raw_factor_snapshot import FIELDS
from scripts.v51_adaptive_ridge_research import Moments,compare,net,POLICIES
from scripts.v51_issuer_depth import load_frozen_calendar,EXPECTED_HASH

HISTORY=6
MIN_COVERAGE=.99
SLIP=10

def average(values):
    return float(np.mean(values)) if len(values) else None

def factor_report(cohort,windows,h):
    col=24+HORIZONS.index(h)
    groups={f:[] for f in FIELDS}
    for w in windows:
        a=cohort.matrix(cohort.index[w["signal"]])
        y=a[:,col]
        valid=np.isfinite(y)
        for j,f in enumerate(FIELDS):
            v=ic(a[valid,12+j],y[valid])
            if v is not None:
                groups[f].append(v)
    return [{"factor":f,"defined_ic_windows":len(v),"undefined_ic_windows":len(windows)-len(v),
             "mean_rank_ic":average(v),"positive_ic_fraction":average([x>0 for x in v]),
             "ic_std":float(np.std(v,ddof=1)) if len(v)>1 else None}
            for f,v in groups.items()]

def gate(history,signal,policy):
    # Past outcomes can be used only if their exit strictly precedes signal.
    matured=[w for w in history if w["exit"]<signal]
    recent=matured[-HISTORY:]
    if len(recent)<HISTORY:
        return False,"INSUFFICIENT_MATURE_WINDOWS"
    scores=[]
    for w in recent:
        v=w["models"][policy]["rank_ic_complete_case"]
        n=w["cohort_rows"]
        if (n<=0 or (n-w["missing_label_rows"])/n<MIN_COVERAGE or
                v is None or not math.isfinite(v)):
            return False,"INSUFFICIENT_IC_QUALITY"
        scores.append(v)
    if average(scores)<=0 or sum(x>0 for x in scores)<HISTORY//2:
        return False,"NONPOSITIVE_RECENT_IC"
    return True,"HEALTH_GATE_PASS"

def replay_gate(windows,policy,prior=()):
    if policy not in POLICIES:
        raise ValueError("POLICY")
    history=list(prior)
    counts=Counter()
    gated=[]
    ungated=[]
    decisions=[]
    for w in windows:
        signal=w["signal"]
        if not signal<w["exit"] or (history and history[-1]["signal"]>=signal):
            raise ValueError("WINDOW_ORDER")
        active,reason=gate(history,signal,policy)
        counts[reason]+=1
        counts["active" if active else "abstain"]+=1
        row=w["models"][policy]
        d={"signal":signal,"exit":w["exit"],"active":active,"reason":reason}
        # Common complete-cohort comparison: never select by future completeness.
        if w["missing_label_rows"]==0:
            gross=row["raw_gross"]
            baseline=net(gross,SLIP)
            scenario=baseline if active else 0.
            gated.append(scenario)
            ungated.append(baseline)
            counts["complete_comparison_windows"]+=1
            d["net_scenario"]=scenario
            d["ungated_net_scenario"]=baseline
        elif active:
            counts["active_unsettled_comparison_windows"]+=1
        else:
            counts["abstain_incomplete_comparison_windows"]+=1
        decisions.append(d)
        history.append(w)
    return {"counts":dict(counts),"mean_net_gated_complete_windows":average(gated),
            "mean_net_ungated_complete_windows":average(ungated),
            "mean_net_difference_complete_windows":average([a-b for a,b in zip(gated,ungated)]),
            "worst_net_gated_complete_window":min(gated) if gated else None,
            "worst_net_ungated_complete_window":min(ungated) if ungated else None,
            "decisions":decisions}

def run(root,calendar,key):
    cohort=load_cohort(root,calendar,key)
    results=[]
    for h in HORIZONS:
        moments=Moments(cohort,h)
        prior=[]
        for year in ("2025","2026"):
            start=next(i for i,d in enumerate(calendar) if d.startswith(year))
            end=max(i for i,d in enumerate(calendar) if d.startswith(year))+1
            report=compare(cohort,start,end,h,moments)
            windows=report["windows"]
            expected={("2025",5):40,("2026",5):36,("2025",20):11,("2026",20):10}[year,h]
            if len(windows)!=expected:
                raise ValueError("PINNED_WINDOW_COUNTS")
            baseline={("2025",5):.05718205540063128,("2026",5):-.05705438574712448,
                      ("2025",20):.01879861391828016,("2026",20):-.0617212627375648}[year,h]
            if abs(report["models"]["annual_fixed"]["mean_complete_case_rank_ic"]-baseline)>1e-8:
                raise ValueError("BASELINE_DRIFT")
            results.append({"year":year,"horizon":h,"windows":len(windows),
                "factor_ic":factor_report(cohort,windows,h),
                "health_gate":{p:replay_gate(windows,p,prior) for p in POLICIES}})
            prior.extend(windows)
    return {"status":"FACTOR_HEALTH_EXPLORATORY_REPLAY_COMPLETE",
            "pair_counts":dict(cohort.counts),"raw_sha256":RAW_HASH,"scenario_sha256":ADJ_HASH,
            "reference_sha256":EXPECTED_HASH,"gate_history_windows":HISTORY,
            "minimum_prior_label_coverage":MIN_COVERAGE,"gate_minimum_positive_fraction":.5,
            "gate_requires_positive_mean_ic":True,"prior_exit_strictly_before_signal":True,
            "no_reversal":True,"abstention_zero_return_assumption":True,
            "slippage_each_way_bps":SLIP,"results":results,
            "univariate_ic_not_causal_attribution":True,"complete_case_ic_subject_to_bias":True,
            "complete_cohort_net_comparison_only":True,"no_continuous_portfolio_simulation":True,
            "raw_price_labels_only":True,"historical_point_in_time_verified":False,
            "test_years_previously_examined":True,"true_prospective_holdout":False,
            "survivorship_bias_present":True,"approved_training_rows":0,"approved_total_return_rows":0,
            "production_neon_writes":0,"line_messages_sent":0,"http_requests":0,"model_release":"BLOCKED"}

if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--root",type=Path,required=True)
    p.add_argument("--calendar-supplement",type=Path,required=True)
    p.add_argument("--vault",type=Path,required=True)
    a=p.parse_args()
    from scripts.twse_archive_key_vault import load_archive_key_hex
    calendar=load_frozen_calendar(a.root,a.calendar_supplement)
    key=load_archive_key_hex(a.vault)
    try:
        print(json.dumps(run(a.root,calendar,key),indent=2,allow_nan=False))
    finally:
        del key
