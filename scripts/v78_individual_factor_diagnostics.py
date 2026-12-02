"""Fixed univariate factor diagnostics on the authenticated historical research panel.
No factor direction selection, refitting, prediction or approved trading weights.
"""
import argparse
import json
from pathlib import Path
import numpy as np
from scripts.v51_raw_factor_snapshot import FIELDS
from scripts.v51_paired_ridge_research import ic
from scripts.v51_expanded_chip_fixed_research import Panel,TOTAL,FEATURE_SHA
from scripts.v51_expanded_chip_join import run as join_run
from scripts.v51_issuer_depth import load_frozen_calendar
from scripts.v51_probability_calibration import schedule
from scripts.v68_partial_position_research import position_stats,require
from scripts.v70_net_win_classification import empty_stats,summarize_group
from scripts.v67_validation_research_bounds import read_local
from scripts.v51_continuation_seed import _is_reparse
from scripts.v75_frozen_ensemble_allocation import WINDOWS

NAMES=tuple("reference_"+f.removeprefix("raw_") if f.startswith("raw_") else f for f in FIELDS)+(
    "foreign_net20_over_volume20_lag1","trust_net20_over_volume20_lag1","dealer_net20_over_volume20_lag1")
PARENT="v77-local-acceptance-20261203-040848-293.json"
SLIPS=(10,25,50)
BINS=("Q1","Q2","Q3","Q4","Q5")

def quantiles(x):
    x=np.asarray(x,float)
    require(x.ndim==1 and len(x)>=10 and np.isfinite(x).all() and np.all(np.abs(x)<1),"RANK_INPUT")
    # Midrank buckets preserve ties; equal-sized bins are not forced.
    # Constant or binary factors can have empty extreme buckets.
    b=np.searchsorted(np.array([-.6,-.2,.2,.6]),x,side="right")
    return [np.flatnonzero(b==i) for i in range(5)]

def distribution(values):
    a=np.asarray(values,float)
    require(a.ndim==1 and np.isfinite(a).all(),"DIAGNOSTIC_VALUES")
    mean=float(a.mean()) if len(a) else None
    sd=float(a.std(ddof=1)) if len(a)>1 else None
    return {"valid_windows":len(a),"mean":mean,"sample_std":sd,
            "icir_unannualized":mean/sd if sd is not None and sd>1e-12 else None,
            "positive_fraction":float(np.mean(a>0)) if len(a) else None}

def correlations(x):
    require(x.ndim==2 and x.shape[1]==15 and len(x)>=10 and np.isfinite(x).all(),"CORRELATION_INPUT")
    z=x-x.mean(axis=0)
    norms=np.linalg.norm(z,axis=0)
    denom=np.outer(norms,norms)
    valid=denom>1e-14
    a=np.divide(z.T@z,denom,out=np.zeros((15,15)),where=valid)
    return np.clip(a,-1,1),valid

def window(a,h):
    require(h in (5,20) and a.ndim==2 and a.shape[1]==17 and len(a)>=10
            and np.isfinite(a[:,:15]).all() and not np.isinf(a[:,15:]).any(),"WINDOW_INPUT")
    y=a[:,15+(5,20).index(h)]
    v=np.isfinite(y)
    factors={}
    for j,name in enumerate(NAMES):
        x=a[:,j]
        bins=quantiles(x)
        require(sum(map(len,bins))==len(y),"BIN_CONSERVATION")
        groups={g:{str(s):position_stats(y,idx,s) if len(idx) else empty_stats()
                   for s in SLIPS} for g,idx in zip(BINS,bins,strict=True)}
        factors[name]={"rank_ic":ic(x[v],y[v]),"distinct_ranks":len(np.unique(x)),
                       "bins":groups}
    c,ok=correlations(a[:,:15])
    return {"cohort_rows":len(y),"cohort_missing":int((~v).sum()),"factors":factors,
            "factor_correlations":[[float(c[i,j]) if ok[i,j] else None for j in range(15)] for i in range(15)]}

def summarize(rows):
    require(bool(rows),"NO_WINDOWS")
    out={}
    for name in NAMES:
        data=[r["factors"][name] for r in rows]
        vals=[r["rank_ic"] for r in data if r["rank_ic"] is not None]
        groups={g:{str(s):summarize_group([r["bins"][g][str(s)] for r in data]) for s in SLIPS} for g in BINS}
        spread={}
        for s in SLIPS:
            differences=[]
            for r in data:
                a,b=(r["bins"][g][str(s)] for g in ("Q5","Q1"))
                if a["known"] and b["known"]:
                    differences.append(a["net_sum"]/a["known"]-b["net_sum"]/b["known"])
            spread[str(s)]={"matched_windows":len(differences),"mean_known_only_Q5_minus_Q1":
                            float(np.mean(differences)) if differences else None}
        out[name]={"rank_ic":distribution(vals),"constant_factor_windows":sum(r["distinct_ranks"]==1 for r in data),
                   "bins":groups,"paired_window_spread":spread}
    corr=[]
    for i in range(15):
        row=[]
        for j in range(15):
            vals=[r["factor_correlations"][i][j] for r in rows if r["factor_correlations"][i][j] is not None]
            row.append({"windows":len(vals),"mean":float(np.mean(vals)) if vals else None})
        corr.append(row)
    return {"factors":out,"equal_window_factor_rank_correlations":corr,
            "cohort_rows":sum(r["cohort_rows"] for r in rows),"cohort_missing":sum(r["cohort_missing"] for r in rows)}

def run(root,supplement,key):
    p,digest=read_local(root,PARENT)
    require(p["status"]=="V77_PROTECTIVE_ALLOCATION_RESEARCH_COMPLETE" and p["scenario_count"]==480
            and p["model_release"]=="BLOCKED" and p["trade_authorized"] is False
            and p["approved_training_rows"]==p["approved_total_return_rows"]==0,"PARENT_SCOPE")
    calendar=load_frozen_calendar(root,supplement)
    require(calendar[-1]=="2026-11-27","CALENDAR_END")
    panel=Panel(calendar)
    proof=join_run(root,calendar,key,on_lag1=panel.receive)
    days,meta=panel.finish(proof)
    require(meta["research_rows"]==TOTAL and meta["keyed_feature_sha256"]==FEATURE_SHA
            and meta["small_cohort_excluded_rows"]==0,"PANEL_SCOPE")
    start=next(i for i,d in enumerate(calendar) if d.startswith("2025"))
    split=next(i for i,d in enumerate(calendar) if d.startswith("2026"))
    results=[]
    for year,lo,hi in ((2025,start,split),(2026,split,len(calendar))):
        for h in (5,20):
            ii=schedule(days,lo,hi,h)
            require(len(ii)==WINDOWS[year,h] and all(lo<=i<i+h<hi for i in ii),"WINDOW_SCOPE")
            rows=[{"signal_date":calendar[i],"exit_date":calendar[i+h],**window(days[i],h)} for i in ii]
            results.append({"year":year,"horizon":h,"scheduled_windows":len(rows),
                            **summarize(rows),"window_records":rows})
    return {"status":"V78_INDIVIDUAL_FACTOR_DIAGNOSTICS_COMPLETE",**meta,
            "v77_local_report_sha256":digest,"parent_report_not_independently_authenticated":True,
            "factor_names":list(NAMES),"factor_count":15,"factor_horizon_year_comparisons":60,
            "quantile_cost_comparisons":900,"results":results,"model_fit_runs":0,
            "equal_window_rank_ic_not_annualized":True,"rank_before_label_filter":True,
            "ties_preserved_bins_can_be_empty":True,"no_factor_direction_or_weight_selected":True,
            "bottom_bucket_is_long_diagnostic_not_short":True,"spread_not_tradable_long_short_return":True,
            "factor_correlation_on_full_feature_cohort":True,"complete_case_outcomes_subject_to_selection_bias":True,
            "historical_years_previously_examined":True,"true_prospective_holdout":False,
            "historical_publication_time_verified":False,"survivorship_bias_present":True,
            "raw_price_not_total_return":True,"no_portfolio_performance_claim":True,
            "approved_training_rows":0,"approved_total_return_rows":0,"model_release":"BLOCKED",
            "trade_authorized":False,"http_requests":0,"production_neon_writes":0,"line_messages_sent":0}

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
    print(json.dumps({**result,"results":[{"year":r["year"],"horizon":r["horizon"],
        "scheduled_windows":r["scheduled_windows"],"cohort_rows":r["cohort_rows"],
        "cohort_missing":r["cohort_missing"],"factors":{name:{"rank_ic":v["rank_ic"],
        "constant_factor_windows":v["constant_factor_windows"],
        "Q1_at_10bps":v["bins"]["Q1"]["10"],"Q5_at_10bps":v["bins"]["Q5"]["10"],
        "paired_window_spread_at_10bps":v["paired_window_spread"]["10"]}
        for name,v in r["factors"].items()}} for r in result["results"]]},indent=2,allow_nan=False))

if __name__=="__main__":
    main()
