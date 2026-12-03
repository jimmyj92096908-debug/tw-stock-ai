"""V105A report-only robustness audit. No replay, optimization, or policy selection.

V104 aggregate JSON cannot establish trade identities, independent samples,
authenticity, portfolio NAV, or execution. Treat its figures as retrospective.
"""
import argparse
from pathlib import Path
from decimal import Decimal as D, localcontext
import hashlib
import json
from scripts import v104_matched_swing_backtest as v104
from scripts import v104_historical_swing_pilot as pilot
from scripts import v99_trailing_lifecycle_research as trail

GROUPS=("all_raw_paths","no_observed_outcome_action_subset",
        "no_observed_history_or_outcome_action_subset")
# Screening floor only, not statistical power or a release criterion.
MIN_MATCHED=100
MIN_WINDOWS=5
MIN_WINDOW_MATCHED=10

def require(ok,code):
    if not ok:
        raise ValueError(code)

def count(x):
    require(type(x) is int and x>=0,"COUNT")
    return x

def number(x):
    if x is None:
        return None
    require(isinstance(x,str),"NUMBER")
    try:
        v=D(x)
    except ArithmeticError:
        raise ValueError("NUMBER") from None
    require(v.is_finite(),"NUMBER")
    return v

def near(a,b):
    return abs(a-b)<=D("1e-24")*max(D(1),abs(a),abs(b))

def mean(values):
    return sum(values,D(0))/len(values) if values else None

def enc(x):
    return None if x is None else str(x)

def check_summary(s):
    n,m,z=map(count,(s["candidate_count"],s["matched_count"],s["excluded_unmatched_count"]))
    require(n==m+z and set(s["arms"])==set(v104.ARMS),"SUMMARY_SCOPE")
    base=number(s["arms"]["hold20"]["mean_common_end_net_return"])
    for name,a in s["arms"].items():
        require(count(a["matched"])==m and count(a["realized"])+count(a["open_censored"])==m,"ARM_COUNTS")
        require(count(a["capture_denominator_count"])<=m,"CAPTURE_COUNT")
        value=number(a["mean_common_end_net_return"])
        delta=number(a["mean_paired_delta_vs_hold20"])
        capture=number(a["mean_common_mfe_capture"])
        require((value is None)==(m==0) and (delta is None)==(m==0),"ARM_MISSING")
        require((capture is None)==(a["capture_denominator_count"]==0),"CAPTURE_MISSING")
        require(m==0 or near(value-base,delta),"PAIRED_DELTA")
        win=number(a["realized_win_rate"])
        require((win is None)==(a["realized"]==0) and (win is None or 0<=win<=1),"WIN_RATE")
        require(name not in ("hold20","hold40","hold60") or a["open_censored"]==0,"HORIZON_CENSOR")
        for h in ("5","20"):
            f=a["post_exit_continuation"][h]
            k=count(f["known"])
            require(k<=a["realized"] and (number(f["mean_high_vs_exit"]) is None)==(k==0),"FOLLOWUP")
    return n,m

def compact(s):
    return {"candidates":s["candidate_count"],"matched":s["matched_count"],
            "unmatched":s["excluded_unmatched_count"],"arms":{
        name:{"mean_net_return":a["mean_common_end_net_return"],
              "capture":a["mean_common_mfe_capture"],"capture_n":a["capture_denominator_count"],
              "realized":a["realized"],"open":a["open_censored"],"win_rate":a["realized_win_rate"],
              "profit_factor":a["realized_profit_factor"],"holding_sessions":a["mean_holding_sessions"],
              "drawdown":a["mean_single_position_drawdown"],"giveback":a["mean_known_preexit_high_giveback"],
              "post_exit20":a["post_exit_continuation"]["20"],
              "delta_hold20":a["mean_paired_delta_vs_hold20"]} for name,a in s["arms"].items()}}

def audit(report):
    with localcontext() as ctx:
        ctx.prec=40
        return _audit(report)

def _audit(report):
    require(report["status"]=="V104_PRICE_VOLUME_PILOT_COMPLETE" and
            report["snapshot_sha256"]==pilot.SNAPSHOT_HASH and report["observed_event_sha256"]==pilot.FINAL_HASH,
            "REPORT_PIN_FIELDS")
    require(report["model_release"]=="BLOCKED" and report["trade_authorized"] is False and
            report["portfolio_performance"] is False and report["no_model_or_policy_selected"] is True,
            "RESEARCH_GATES")
    require((report["warmup_sessions"],report["search_sessions"],report["common_outcome_sessions"])==
            (pilot.WARMUP,pilot.SEARCH,pilot.COMMON) and report["cost_scenario"]==pilot.COSTS,"PILOT_CONFIG")
    groups=[check_summary(report[k]) for k in GROUPS]
    require(all(groups[i][j]>=groups[i+1][j] for i in range(2) for j in range(2)),"SUBSET_COUNTS")
    n,m=groups[0]
    require(count(report["counts"]["selected_signals"])==n,"SIGNAL_COUNTS")
    windows=report["windows"]
    require(len(windows)==count(report["window_count"]),"WINDOW_COUNT")
    previous=None
    totals=[0,0]
    nonempty=[]
    rows=[]
    for w in windows:
        a,b,c=map(trail.day,(w["anchor"],w["last_search_date"],w["latest_common_end"]))
        require(a<=b<c and (previous is None or previous<a),"WINDOW_ORDER")
        previous=c
        ni,mi=check_summary(w["summary"])
        totals[0]+=ni;totals[1]+=mi
        rows.append({"anchor":a,"end":c,"candidates":ni,"matched":mi})
        if mi:
            nonempty.append(w)
    require(totals==[n,m],"WINDOW_CONSERVATION")
    robust={}
    for name in v104.ARMS:
        weighted=[]; equal=[]; captures=[]
        for w in nonempty:
            s=w["summary"];a=s["arms"][name];k=s["matched_count"]
            value=number(a["mean_common_end_net_return"])
            delta=number(a["mean_paired_delta_vs_hold20"])
            weighted.append((k,value,delta));equal.append(delta)
            cn=a["capture_denominator_count"]
            if cn:
                captures.append((cn,number(a["mean_common_mfe_capture"])))
        overall=report[GROUPS[0]]["arms"][name]
        require(sum(x[0] for x in captures)==overall["capture_denominator_count"],"WINDOW_CAPTURE_COUNT")
        if m:
            require(near(sum(k*x for k,x,d in weighted)/m,number(overall["mean_common_end_net_return"])) and
                    near(sum(k*d for k,x,d in weighted)/m,number(overall["mean_paired_delta_vs_hold20"])),"WINDOW_MEAN")
        if captures:
            require(near(sum(k*x for k,x in captures)/sum(k for k,x in captures),number(overall["mean_common_mfe_capture"])),"WINDOW_CAPTURE_MEAN")
        total_delta=sum(k*d for k,x,d in weighted)
        leave=[(total_delta-k*d)/(m-k) for k,x,d in weighted if m>k]
        robust[name]={"positive_delta_windows":sum(d>0 for d in equal),
            "negative_delta_windows":sum(d<0 for d in equal),
            "zero_delta_windows":sum(d==0 for d in equal),
            "equal_window_mean_delta":enc(mean(equal)),
            "leave_one_window_out_min_delta":enc(min(leave)) if leave else None,
            "leave_one_window_out_max_delta":enc(max(leave)) if leave else None,
            "leave_one_window_out_count":len(leave)}
    sufficient=sum(w["summary"]["matched_count"]>=MIN_WINDOW_MATCHED for w in nonempty)
    reasons=[]
    if m<MIN_MATCHED:
        reasons.append("TOO_FEW_MATCHED_ENTRIES")
    if sufficient<MIN_WINDOWS:
        reasons.append("TOO_FEW_POPULATED_NONOVERLAPPING_WINDOWS")
    return {"status":"V105A_REPORT_DIAGNOSTICS_COMPLETE","source_report_independently_authenticated":False,
            "groups":{k:compact(report[k]) for k in GROUPS},"window_counts":rows,
            "nonempty_windows":len(nonempty),"windows_with_minimum_matches":sufficient,
            "largest_window_share":enc(D(max(w["summary"]["matched_count"] for w in nonempty))/m) if m else None,
            "all_raw_window_robustness":robust,
            "diagnostic_floor":{"matches":MIN_MATCHED,"windows":MIN_WINDOWS,"matches_per_window":MIN_WINDOW_MATCHED},
            "diagnostic_floor_pass":not reasons,"diagnostic_floor_failures":reasons,
            "floor_is_not_statistical_significance_or_release_gate":True,
            "subset_window_robustness_not_available_from_v104_report":True,
            "trade_identity_and_portfolio_nav_not_available":True,
            "historical_availability_verified":False,"corporate_actions_verified":False,
            "true_prospective_holdout":False,"no_policy_selected":True,"model_fit_runs":0,
            "approved_training_rows":0,"model_release":"BLOCKED","trade_authorized":False,
            "http_requests":0,"production_neon_writes":0,"line_messages_sent":0}

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--report",type=Path,required=True)
    p.add_argument("--output",type=Path,required=True)
    a=p.parse_args()
    root=a.report.absolute().parent
    require(a.output.absolute().parent==root and a.output.suffix==".json" and not a.output.exists(),"OUTPUT_SCOPE")
    from scripts.v51_continuation_seed import _is_reparse
    require(a.report.is_file() and not _is_reparse(a.report) and a.report.stat().st_size<=20_000_000
            and not any(_is_reparse(x) or (x/".git").exists() for x in (root,*root.parents)),"PRIVATE_REPORT")
    raw=a.report.read_bytes()
    result=audit(json.loads(raw))
    result["source_report_sha256"]=hashlib.sha256(raw).hexdigest()
    with a.output.open("x",encoding="utf-8") as f:
        json.dump(result,f,indent=2,allow_nan=False)
    print(json.dumps(result,indent=2,allow_nan=False))
    print(a.output)

if __name__=="__main__":
    main()
