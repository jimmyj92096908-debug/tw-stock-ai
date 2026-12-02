"""Fixed V60 allocation coverage bounds and V66 quarantined scenario impact.
No re-fit, policy selection, imputation, or promotion to economic labels.
Bounds refer to the existing raw-price proportional-cost research scenario only.
"""
import argparse
from collections import Counter
from fractions import Fraction
from hashlib import sha256
import json
import math
from pathlib import Path
from scripts import v61_validation_label_eligibility as v61
from scripts.v60_allocation_research import POLICIES
from scripts.v51_expanded_chip_fixed_research import FEATURE_SHA
from scripts.v51_continuation_seed import _is_reparse

def require(ok, reason):
    if not ok:
        raise ValueError(reason)

def read_local(root,name):
    p=root/name
    require(p.is_file() and not _is_reparse(p) and p.stat().st_size<32_000_000,"REPORT_PATH")
    raw=p.read_bytes()
    require(len(raw)<32_000_000,"REPORT_SIZE")
    return json.loads(raw,parse_constant=lambda x: (_ for _ in ()).throw(ValueError("NONFINITE"))),sha256(raw).hexdigest()

def nonnegative_int(x):
    return type(x) is int and x>=0

def bounds(records):
    # Missing windows contain no position-level outcomes in the saved V60 report.
    # Never treat only the affected labels as the number of unknown outcomes.
    n=pos=unknown=selected_missing=complete=0
    compounded={k:1. for k in POLICIES}
    for row in records:
        count=row["selected_rows"]
        miss=row["missing_labels"]
        sel=row["selected_missing_labels"]
        require(all(nonnegative_int(x) for x in (count,miss,sel,row["cohort_rows"]))
                and 0<count<=row["cohort_rows"] and sel<=min(count,miss)
                and miss<=row["cohort_rows"],"WINDOW_COUNTS")
        n+=count
        selected_missing+=sel
        if miss:
            require(row["results"]=={},"INCOMPLETE_HAS_RESULTS")
            unknown+=count
            for k,(_,exposure) in POLICIES.items():
                compounded[k]*=1-exposure
        else:
            require(row["results"] and sel==0,"COMPLETE_MISSING_RESULTS")
            complete+=1
            x=row["results"]["10"]
            require(x["selected_trades"]==count and nonnegative_int(x["selected_positive"])
                    and x["selected_positive"]<=count and set(x["policies"])==set(POLICIES),
                    "OUTCOME_COUNTS")
            pos+=x["selected_positive"]
            for k,v in x["policies"].items():
                exposure=POLICIES[k][1]
                require(type(v) in (int,float) and math.isfinite(v) and v>=-exposure
                        and (k!="cash" or v==0),"POLICY_RETURN")
                compounded[k]*=1+v
                require(math.isfinite(compounded[k]),"COMPOUND_OVERFLOW")
    require(n>0,"EMPTY_WINDOWS")
    return {"scheduled_windows":len(records),"complete_windows":complete,
            "selected_positions":n,"selected_positions_with_missing_raw_label":selected_missing,
            "selected_positions_with_unreported_outcomes":unknown,
            "reported_net_wins":pos,
            "selected_net_win_fraction_lower":pos/n,
            "selected_net_win_fraction_upper":(pos+unknown)/n,
            "long_only_missing_window_total_loss_stress":{k:v-1 for k,v in compounded.items()},
            "finite_return_upper_bound_not_established":True,
            "not_actual_portfolio_performance":True}

def identity(row,h=None):
    return (row["horizon"] if h is None else h,row["market"],row["stock_id"],row["signal_date"])

def scenario_impact(labels,report):
    require(report["status"]=="V66_ACTION_ECONOMIC_SCENARIOS_COMPLETE"
            and report["reviewed_paths"]==report["scenario_count"]==7
            and report["reference_parity_count"]==4
            and report["approved_training_rows"]==report["approved_total_return_rows"]==0
            and report["model_release"]=="BLOCKED" and report["trade_authorized"] is False
            and report["all_other_actions_coverage_verified"] is False,"V66_REPORT")
    roster={identity(r):r for r in labels}
    require(len(roster)==len(labels),"DUPLICATE_LABEL")
    seen=set()
    out=[]
    for r in report["rows"]:
        k=identity(r,20)
        require(k in roster and k not in seen,"SCENARIO_IDENTITY")
        seen.add(k)
        label=roster[k]
        require(label["disposition"]=="INTERIOR_REVIEW_BLOCKED"
                and "CORPORATE_ACTION_HALT" in label["gap_categories"]
                and label["entry_date"]==r["entry_date"] and label["exit_date"]==r["exit_date"]
                and r["training_eligible"] is False and r["total_return"] is None
                and r["source_vintage_authenticated"] is False
                and r["actual_cash_receipt_verified"] is False
                and r["all_four_bars_valid"] is True
                and r["reference_and_old_close_parity"] is not False,"SCENARIO_GATE")
        a=Fraction(r["scenario"]["raw_price_ratio"])
        b=Fraction(r["scenario"]["gross_entitlement_return_fraction"])
        require(a>-1 and b>-1,"SCENARIO_RETURN")
        out.append({"horizon":20,"market":r["market"],"stock_id":r["stock_id"],
                    "signal_date":r["signal_date"],"raw_return_fraction":str(a),
                    "candidate_entitlement_return_fraction":str(b),
                    "difference_fraction":str(b-a),"sign_changed":(a>0)!=(b>0),
                    "training_eligible":False})
    require(len(seen)==7,"SCENARIO_COUNT")
    return out,seen

def run(root,evidence,supplement,scenario_name):
    eligibility=v61.run(root,evidence,supplement)
    labels=eligibility["labels"]
    require(len(labels)==95,"FROZEN_LABEL_SCOPE")
    allocation,alloc_hash=read_local(root,"v60-allocation-research-20261202.json")
    actions,action_hash=read_local(root,scenario_name)
    require(allocation["status"]=="V60_ALLOCATION_POLICY_RESEARCH_COMPLETE"
            and allocation["research_rows"]==1005064 and allocation["research_dates"]==810
            and allocation["keyed_feature_sha256"]==FEATURE_SHA
            and allocation["approved_training_rows"]==0
            and allocation["model_release"]=="BLOCKED"
            and allocation["historical_test_previously_examined"] is True
            and allocation["true_prospective_holdout"] is False,"V60_REPORT")
    impact,seen=scenario_impact(labels,actions)
    groups=Counter((r["horizon"],r["signal_date"]) for r in labels)
    output=[]
    horizons=set()
    for x in allocation["results"]:
        h=x["horizon"]
        require(h in (5,20) and h not in horizons and x["validation_policy"] is None,"ALLOCATION_SCOPE")
        horizons.add(h)
        rec=x["validation_window_records"]
        require(len({r["signal_date"] for r in rec})==len(rec)
                and all(r["signal_date"].startswith("2025") and
                        groups[h,r["signal_date"]]==r["missing_labels"] for r in rec)
                and sum(r["missing_labels"] for r in rec)==sum(n for (hh,_),n in groups.items() if hh==h),
                "MISSING_LABEL_PARITY")
        b=bounds(rec)
        require((b["scheduled_windows"],b["complete_windows"])=={5:(37,14),20:(11,1)}[h],"WINDOW_SCOPE")
        counts=Counter("ENDPOINT_UNAVAILABLE" if r["disposition"]=="ENDPOINT_BLOCKED" else
                       "ACTION_SCENARIO_ONLY" if identity(r) in seen else "INTERIOR_UNAPPROVED"
                       for r in labels if r["horizon"]==h)
        output.append({"horizon":h,"quarantine_counts":dict(counts),**b})
    require(horizons=={5,20},"HORIZON_SCOPE")
    return {"status":"V67_VALIDATION_RESEARCH_BOUNDS_COMPLETE",
            "input_local_reports_sha256":{"allocation":alloc_hash,"action_scenarios":action_hash},
            "owner_local_reports_not_independently_authenticated":True,
            "affected_labels":95,"scenario_impact_rows":impact,
            "scenario_sign_changes":sum(r["sign_changed"] for r in impact),
            "results":output,"missing_returns_not_imputed":True,
            "unreported_outcomes_bounds_not_confidence_intervals":True,
            "stress_is_hypothetical_total_loss_of_unreported_equity_sleeve":True,
            "no_2026_reselection_or_refit":True,"model_fit_runs":0,
            "approved_training_rows":0,"approved_total_return_rows":0,"model_release":"BLOCKED",
            "trade_authorized":False,"http_requests":0,"production_neon_writes":0,"line_messages_sent":0}

def main():
    p=argparse.ArgumentParser(description=__doc__)
    for n in ("root","evidence","calendar-supplement","output"):
        p.add_argument("--"+n,type=Path,required=True)
    p.add_argument("--scenario-name",default="v66-repaired-acceptance-20261202-152845-100.json")
    a=p.parse_args()
    root,out=a.root.absolute(),a.output.absolute()
    require(Path(a.scenario_name).name==a.scenario_name and a.scenario_name.endswith(".json"),"SCENARIO_PATH")
    require(out.parent==root and out.suffix==".json"
            and not any(_is_reparse(x) or not x.is_dir() or (x/".git").exists()
                        for x in (root,*root.parents)),"PRIVATE_OUTPUT_PATH")
    result=run(root,a.evidence.absolute(),a.calendar_supplement.absolute(),a.scenario_name)
    with out.open("x",encoding="utf-8") as f:
        json.dump(result,f,ensure_ascii=False,indent=2,allow_nan=False)
    print(json.dumps({k:v for k,v in result.items() if k!="scenario_impact_rows"},indent=2,allow_nan=False))

if __name__=="__main__":
    main()
