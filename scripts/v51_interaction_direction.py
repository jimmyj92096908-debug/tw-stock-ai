"""Fixed interaction direction research; no test-driven tuning or deployment."""
import argparse
import json
import math
from pathlib import Path
import numpy as np
from scripts.v51_direction_classifier import evaluate
from scripts.v51_expanded_chip_fixed_research import Panel,FEATURE_SHA
from scripts.v51_expanded_chip_join import run as join_run
from scripts.v51_issuer_depth import load_frozen_calendar
from scripts.v51_issuer_3416_cash_capture import write_json
from scripts.v51_continuation_seed import _is_reparse,read_bounded

TERMS=((0,0),(1,1),(4,4),(0,1),(0,4),(1,5),(0,6),(1,12),(1,13),(12,13))
LINEAR=list(range(15))
NONLINEAR=LINEAR+list(range(17,17+len(TERMS)))

def augment(a):
    if a.ndim!=2 or a.shape[1]!=17 or not np.isfinite(a[:,:15]).all() or np.isinf(a[:,15:]).any():
        raise ValueError("INTERACTION_INPUT")
    # Keep the outcome columns at 15/16. Interaction inputs never include outcomes.
    x=a[:,:15]
    return np.column_stack((a,*[x[:,i]*x[:,j] for i,j in TERMS]))

def compare(linear,nonlinear):
    fields=("horizon","training_rows","training_dates","last_training_exit",
            "calibration_windows","calibration_last_exit","calibration_labeled_rows",
            "calibration_missing_labels","test_windows","test_first_signal","test_last_exit",
            "test_labeled_rows","test_missing_labels","calibration_base_up_fraction")
    if any(linear[k]!=nonlinear[k] for k in fields):
        raise ValueError("INTERACTION_COHORT")
    a,b=linear["window_diagnostics"],nonlinear["window_diagnostics"]
    if len(a)!=len(b) or len(a)!=linear["test_windows"]:
        raise ValueError("INTERACTION_WINDOW_COUNT")
    ds=[]
    for x,y in zip(a,b):
        if any(x[k]!=y[k] for k in ("signal_date","exit_date","labeled","missing")):
            raise ValueError("INTERACTION_WINDOW_IDENTITY")
        if (x["brier_improvement"] is None)!=(y["brier_improvement"] is None):
            raise ValueError("INTERACTION_MISSINGNESS")
        if x["brier_improvement"] is not None:
            ds.append(y["brier_improvement"]-x["brier_improvement"])
    if not ds or not all(math.isfinite(d) for d in ds):
        raise ValueError("INTERACTION_DELTAS")
    leave=[(sum(ds)-d)/(len(ds)-1) for d in ds] if len(ds)>1 else []
    return {"paired_windows":len(ds),"mean_window_brier_improvement_over_linear":sum(ds)/len(ds),
            "windows_beating_linear":sum(d>0 for d in ds),
            "leave_one_window_out_mean_delta_range":[min(leave),max(leave)] if leave else None,
            "brier_skill_delta":nonlinear["brier_skill"]-linear["brier_skill"],
            "mean_window_auc_delta":None if any(r["mean_window_auc"] is None for r in (linear,nonlinear))
            else nonlinear["mean_window_auc"]-linear["mean_window_auc"]}

def verify_prior(prior,h,recomputed):
    if (prior.get("status")!="DIRECT_DIRECTION_CLASSIFICATION_RESEARCH_COMPLETE"
        or prior.get("keyed_feature_sha256")!=FEATURE_SHA or prior.get("research_rows")!=1005064
        or prior.get("model_release")!="BLOCKED" or prior.get("true_prospective_holdout") is not False):
        raise ValueError("INTERACTION_PRIOR")
    rows=[r for r in prior["results"] if r["model"]=="technical_chip15" and r["horizon"]==h]
    if len(rows)!=1:
        raise ValueError("INTERACTION_PRIOR_ROSTER")
    r=rows[0]
    for k in ("training_rows","training_dates","test_labeled_rows","test_missing_labels","test_windows"):
        if r[k]!=recomputed[k]:
            raise ValueError("INTERACTION_PRIOR_COHORT")
    for k in ("brier_skill","log_loss_improvement","pooled_auc","mean_window_auc"):
        if not math.isclose(r[k],recomputed[k],rel_tol=1e-6,abs_tol=1e-8):
            raise ValueError("INTERACTION_PRIOR_METRICS")

def run(root,calendar,key,prior):
    panel=Panel(calendar)
    proof=join_run(root,calendar,key,on_lag1=panel.receive)
    days,meta=panel.finish(proof)
    results=[]
    for h in (5,20):
        r=evaluate(days,calendar,h,LINEAR)
        verify_prior(prior,h,r)
        results.append({"horizon":h,"linear":r})
    # Release old panel backing buffers before fitting wider models.
    expanded={i:augment(a) for i,a in days.items()}
    del days,panel
    for r in results:
        h=r["horizon"]
        r["interaction"]=evaluate(expanded,calendar,h,NONLINEAR)
        r["paired_comparison"]=compare(r["linear"],r["interaction"])
    return {"status":"FIXED_INTERACTION_DIRECTION_RESEARCH_COMPLETE",**meta,
            "interaction_terms_zero_based":[list(t) for t in TERMS],
            "base_features":15,"expanded_features":len(NONLINEAR),"results":results,
            "prior_linear_metrics_reproduced":True,"training_before_2025":True,
            "calibration_year":2025,"diagnostic_test_year":2026,
            "historical_test_previously_examined":True,"true_prospective_holdout":False,
            "purged_label_maturity":True,"nonoverlapping_calibration_and_test_windows":True,
            "raw_price_labels_not_total_return":True,"survivorship_bias_present":True,
            "historical_publication_time_verified":False,"cross_stock_dependence_not_independent_samples":True,
            "leave_one_window_out_is_descriptive_not_confidence_interval":True,
            "model_fit_runs":4,"hyperparameter_search_runs":0,"model_artifacts_persisted":0,
            "approved_training_rows":0,"new_predictions_issued":0,"model_release":"BLOCKED",
            "trade_authorized":False,"http_requests":0,"production_neon_writes":0,"line_messages_sent":0}

def main():
    p=argparse.ArgumentParser(description=__doc__)
    for n in ("root","calendar-supplement","vault","prior-report","output"):
        p.add_argument("--"+n,type=Path,required=True)
    a=p.parse_args()
    if (a.output.parent.resolve()!=a.root.resolve() or a.output.suffix!=".json"
        or a.output.exists() or a.output.is_symlink() or any(_is_reparse(x) for x in (a.root,*a.root.parents))
        or a.prior_report.parent.resolve()!=a.root.resolve() or _is_reparse(a.prior_report)):
        raise ValueError("INTERACTION_PATH")
    prior=json.loads(read_bounded(a.prior_report,8*1024*1024))
    calendar=load_frozen_calendar(a.root,a.calendar_supplement)
    if calendar[-1]!="2026-11-27":
        raise ValueError("INTERACTION_REFERENCE")
    from scripts.twse_archive_key_vault import load_archive_key_hex
    key=load_archive_key_hex(a.vault)
    try:
        r=run(a.root,calendar,key,prior)
    finally:
        del key
    write_json(a.output,r)
    print(json.dumps({**r,"results":[{"horizon":x["horizon"],"paired_comparison":x["paired_comparison"],
        **{k:{q:v for q,v in x[k].items() if q!="window_diagnostics"} for k in ("linear","interaction")}} for x in r["results"]]},indent=2,allow_nan=False))

if __name__=="__main__":
    main()
