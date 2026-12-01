"""Validation-only convex probability ensemble; research, not deployed weights."""
import argparse
import itertools
import json
from pathlib import Path
import numpy as np
from scripts.v51_expanded_chip_fixed_research import Panel
from scripts.v51_expanded_chip_join import run as join_run
from scripts.v51_direction_classifier import fit_direction,intercept_offset,sigmoid,auc
from scripts.v51_probability_calibration import schedule,collect,scores,metrics
from scripts.v51_interaction_direction import augment,NONLINEAR
from scripts.v51_issuer_depth import load_frozen_calendar
from scripts.v51_issuer_3416_cash_capture import write_json
from scripts.v51_continuation_seed import _is_reparse

BRANCHES={"technical12":list(range(12)),"institutional3":list(range(12,15)),
          "combined15":list(range(15)),"interaction25":NONLINEAR}
NAMES=("constant",*BRANCHES)
REGISTRY={
 "technical":("research_history","MA RSI ATR SMC momentum trend"),
 "institutional":("research_history","foreign trust dealer lag1"),
 "ownership":("pending","TDCC concentration holder counts 1/4/12 week changes"),
 "credit":("pending","margin financing short balances ratio utilization"),
 "securities_lending":("pending","short-sale lending balance and changes; not all lending"),
 "fundamental":("pending","EPS ROE revenue margin cashflow and debt ratios; vintage required"),
 "valuation":("pending","PE PB dividend and earnings yield; dated vintage required"),
 "industry":("pending","sector relative strength breadth membership history"),
 "liquidity":("pending","turnover value turnover rate price impact"),
 "market":("pending","breadth trend volatility regime; no full-index equivalence"),
 "macro":("pending","US market FX rates semiconductor index actual availability"),
 "corporate_events_governance":("pending","earnings calls buybacks dividends insider holdings pledges disposition"),
 "sentiment":("pending","dated announcements news topic intensity")
}

def candidates():
    # All 1001 five-component simplex allocations in fixed 10 percentage-point steps.
    for a in itertools.product(range(11),repeat=4):
        if sum(a)<=10:
            yield np.array((10-sum(a),*a),dtype=float)/10

def optimize(windows):
    """Equal weight per labeled validation window, not per stock."""
    gram=np.zeros((5,5))
    n=0
    for p,y in windows:
        p=np.asarray(p,float);y=np.asarray(y,float)
        if p.ndim!=2 or p.shape!=(len(y),5) or y.ndim!=1 or not len(y) or not np.isfinite(p).all() or np.any((p<=0)|(p>=1)) or not np.isin(y,(0,1)).all():
            raise ValueError("ENSEMBLE_VALIDATION")
        e=p-y[:,None]
        gram+=e.T@e/len(y)
        n+=1
    if n<5:
        raise ValueError("ENSEMBLE_VALIDATION_WINDOWS")
    gram/=n
    best=None
    count=0
    for w in candidates():
        count+=1
        loss=float(w@gram@w)
        # Prefer higher constant share in numerical ties, then stable enumeration.
        if best is None or loss<best[0]-1e-12 or abs(loss-best[0])<=1e-12 and w[0]>best[1][0]:
            best=(loss,w)
    if count!=1001:
        raise ValueError("ENSEMBLE_GRID")
    return best[1],best[0],count

def prediction_windows(days,indices,h,models,offsets,base):
    col=15+(5,20).index(h)
    result=[]
    for i in indices:
        a=days[i]
        p=np.column_stack([np.full(len(a),base),*[sigmoid(scores(models[k],a,c)+offsets[k]) for k,c in BRANCHES.items()]])
        valid=np.isfinite(a[:,col])
        if valid.any():
            result.append((i,p[valid],(a[valid,col]>0).astype(float),int((~valid).sum())))
        else:
            raise ValueError("ENSEMBLE_EMPTY_WINDOW")
    return result

def assess(windows,w):
    y=np.concatenate([x[2] for x in windows])
    p=np.concatenate([x[1]@w for x in windows])
    b=np.concatenate([x[1][:,0] for x in windows])
    m=metrics(p,y);base=metrics(b,y)
    errors=[float(np.mean((x[1]@w-x[2])**2)) for x in windows]
    deltas=[float(np.mean((x[1][:,0]-x[2])**2))-e for x,e in zip(windows,errors)]
    au=[auc(x[1]@w,x[2]) for x in windows]
    au=[x for x in au if x is not None]
    return {"rows":len(y),"windows":len(windows),"missing_labels":sum(x[3] for x in windows),
        "brier":m["brier"],"log_loss":m["log_loss"],"accuracy_at_0_5":m["accuracy_at_0_5"],
        "ece":m["ece_10_fixed_probability_bins"],"pooled_auc":auc(p,y),
        "mean_window_auc":float(np.mean(au)) if au else None,
        "mean_window_brier":float(np.mean(errors)),
        "mean_window_brier_improvement_vs_constant":float(np.mean(deltas)),
        "windows_beating_constant":sum(v>0 for v in deltas),
        "brier_skill_vs_constant":1-m["brier"]/base["brier"]}

def experiment(days,calendar,h):
    start=next(i for i,d in enumerate(calendar) if d.startswith("2025"))
    split=next(i for i,d in enumerate(calendar) if d.startswith("2026"))
    cal=schedule(days,start,split,h)
    test=schedule(days,split,len(calendar),h)
    if min(len(cal),len(test))<5:
        raise ValueError("ENSEMBLE_WINDOWS")
    models={};offsets={};base=None;train=[]
    for k,c in BRANCHES.items():
        model,last,iterations=fit_direction(days,start,h,c)
        models[k]=model
        p,y,missing=collect(days,cal,model,h,c)
        offset,b=intercept_offset(p,y)
        if base is not None and base!=b:
            raise ValueError("ENSEMBLE_BASE")
        base=b;offsets[k]=offset
        train.append({"branch":k,"rows":model[-2],"dates":model[-1],"last_exit":calendar[last+h]})
    if len({(r["rows"],r["dates"],r["last_exit"]) for r in train})!=1:
        raise ValueError("ENSEMBLE_TRAIN_COHORT")
    validation=prediction_windows(days,cal,h,models,offsets,base)
    weights,objective,count=optimize([(p,y) for _,p,y,_ in validation])
    # Test outcomes are read only after weight selection. No reoptimization.
    diagnostic=prediction_windows(days,test,h,models,offsets,base)
    policies={"optimized_validation":weights,"equal_weight":np.full(5,.2)}
    policies.update({k:np.eye(5)[j] for j,k in enumerate(NAMES)})
    return {"horizon":h,"research_model_blend_weights":dict(zip(NAMES,weights.tolist())),
        "validation_objective":objective,"grid_candidates":count,"training":train,
        "validation_first_signal":calendar[cal[0]],"validation_last_exit":calendar[cal[-1]+h],
        "diagnostic_first_signal":calendar[test[0]],"diagnostic_last_exit":calendar[test[-1]+h],
        "validation_metrics":{k:assess(validation,w) for k,w in policies.items()},
        "diagnostic_metrics":{k:assess(diagnostic,w) for k,w in policies.items()}}

def run(root,calendar,key):
    panel=Panel(calendar)
    proof=join_run(root,calendar,key,on_lag1=panel.receive)
    days,meta=panel.finish(proof)
    expanded={i:augment(a) for i,a in days.items()}
    del days,panel
    return {"status":"VALIDATION_ONLY_ENSEMBLE_WEIGHT_RESEARCH_COMPLETE",**meta,
        "factor_registry":{k:{"status":v[0],"scope":v[1],"production_weight":None} for k,v in REGISTRY.items()},
        "results":[experiment(expanded,calendar,h) for h in (5,20)],
        "weights_are_model_blend_not_individual_factor_importance":True,
        "pending_groups_not_scored_or_imputed":True,"objective":"equal-window Brier loss",
        "training_before_2025":True,"calibration_and_weight_selection_year":2025,
        "calibration_and_weight_selection_share_validation_data":True,
        "diagnostic_test_year":2026,"historical_test_previously_examined":True,
        "true_prospective_holdout":False,"purged_label_maturity":True,
        "survivorship_bias_present":True,"historical_publication_time_verified":False,
        "raw_price_direction_before_costs":True,"ranking_or_profit_weights_optimized":False,
        "model_fit_runs":8,"validation_grid_searches":2,"model_artifacts_persisted":0,
        "new_predictions_issued":0,"approved_training_rows":0,"http_requests":0,
        "production_neon_writes":0,"line_messages_sent":0,"model_release":"BLOCKED","trade_authorized":False}

def main():
    p=argparse.ArgumentParser(description=__doc__)
    for n in ("root","calendar-supplement","vault","output"):
        p.add_argument("--"+n,type=Path,required=True)
    a=p.parse_args()
    if (a.output.parent.resolve()!=a.root.resolve() or a.output.suffix!=".json" or a.output.exists()
        or a.output.is_symlink() or any(_is_reparse(x) for x in (a.root,*a.root.parents))):
        raise ValueError("ENSEMBLE_OUTPUT")
    calendar=load_frozen_calendar(a.root,a.calendar_supplement)
    if calendar[-1]!="2026-11-27":
        raise ValueError("ENSEMBLE_REFERENCE")
    from scripts.twse_archive_key_vault import load_archive_key_hex
    key=load_archive_key_hex(a.vault)
    try:
        result=run(a.root,calendar,key)
    finally:
        del key
    write_json(a.output,result)
    print(json.dumps(result,indent=2,allow_nan=False))

if __name__=="__main__":
    main()
