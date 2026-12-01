"""Cost and downside diagnostics on fixed, non-overlapping research windows."""
import math
import numpy as np
from scripts.v51_adaptive_ridge_research import net

SLIPPAGE=(0,10,25,50)

def sequence_metrics(values):
    a=np.asarray(values,dtype=float)
    if a.ndim!=1 or not np.isfinite(a).all() or np.any(a<=-1):
        raise ValueError("invalid window return")
    if len(a)==0:
        return {"windows":0,"mean":None,"compound":None,"max_drawdown":None,
                "win_rate":None,"sample_std":None,"unannualized_mean_over_std":None}
    wealth=np.concatenate(([1.],np.cumprod(1+a)))
    if not np.isfinite(wealth).all() or np.any(wealth<=0):
        raise ValueError("invalid compounded wealth")
    std=float(a.std(ddof=1)) if len(a)>1 else None
    return {"windows":len(a),"mean":float(a.mean()),"compound":float(wealth[-1]-1),
            "max_drawdown":float(np.min(wealth/np.maximum.accumulate(wealth)-1)),
            "win_rate":float((a>0).mean()),"sample_std":std,
            "unannualized_mean_over_std":float(a.mean()/std) if std is not None and std>1e-12 else None}

def summarize(rows,h):
    previous=None
    complete=[]
    for r in rows:
        if r["signal_date"]>=r["exit_date"] or previous is not None and r["signal_date"]<=previous:
            raise ValueError("OVERLAPPING_WINDOWS")
        previous=r["exit_date"]
        g,b=r["overlay_gross"],r["benchmark_overlay_gross"]
        if (g is None)!=(b is None) or (g is None)!=(r["missing_labels"]>0):
            raise ValueError("WINDOW_MISSINGNESS")
        if g is not None:
            complete.append((g,b))
    out={}
    for slip in SLIPPAGE:
        strategy=[net(g,slip) for g,b in complete]
        benchmark=[net(b,slip) for g,b in complete]
        a,b=sequence_metrics(strategy),sequence_metrics(benchmark)
        out[str(slip)]={"strategy_complete_window_sequence":a,
                        "same_cohort_equal_weight_complete_window_sequence":b,
                        "mean_net_excess":float(np.mean(np.subtract(strategy,benchmark))) if complete else None}
    return {"horizon":h,"scheduled_windows":len(rows),"complete_windows":len(complete),
            "missing_windows":len(rows)-len(complete),"full_scheduled_window_coverage":bool(rows) and len(rows)==len(complete),
            "sequence_metrics_skip_missing_windows":True,"drawdown_at_window_boundaries_only":True,
            "no_annualized_sharpe_or_daily_drawdown":True,"slippage_bps_per_side":out}

def equivalent(a,b):
    if isinstance(a,dict):
        return isinstance(b,dict) and a.keys()==b.keys() and all(equivalent(v,b[k]) for k,v in a.items())
    if isinstance(a,list):
        return isinstance(b,list) and len(a)==len(b) and all(equivalent(x,y) for x,y in zip(a,b))
    if type(a) is float:
        return type(b) in (int,float) and math.isfinite(a) and math.isfinite(b) and math.isclose(a,b,rel_tol=1e-9,abs_tol=1e-11)
    return type(a) is type(b) and a==b

def verify_prior(prior,new):
    if prior.get("status")!="PAIRED_PARTIAL_CASH_OVERLAY_RIDGE_RESEARCH_COMPLETE":
        raise ValueError("PRIOR_STATUS")
    keys=("research_rows","research_dates","small_cohort_excluded_rows","keyed_feature_sha256",
          "overlay_join_counts","overlay_retained_counts","model_fit_runs")
    if any(not equivalent(prior[k],new[k]) for k in keys):
        raise ValueError("PRIOR_PANEL_DRIFT")
    stripped=[{k:v for k,v in r.items() if k not in ("risk_diagnostics","window_records")} for r in new["results"]]
    if not equivalent(prior["results"],stripped):
        raise ValueError("PRIOR_METRIC_DRIFT")
