"""Fixed direct direction classifier, chronological calibration and diagnostic test."""
import argparse
import json
from pathlib import Path
import numpy as np
from scripts.v51_probability_calibration import schedule,collect,metrics,scores
from scripts.v51_daily_chip_research import MODELS
from scripts.v51_expanded_chip_fixed_research import Panel
from scripts.v51_expanded_chip_join import run as join_run
from scripts.v51_issuer_depth import load_frozen_calendar
from scripts.v51_issuer_3416_cash_capture import write_json
from scripts.v51_full_scope_technical import _is_reparse

PENALTY=.01
def sigmoid(z):
    return 1/(1+np.exp(-np.clip(z,-30,30)))

def fit_direction(days,start,h,cols):
    col=15+(5,20).index(h)
    indices=[i for i,a in sorted(days.items()) if i+h<start and np.isfinite(a[:,col]).any()]
    if len(indices)<60:
        raise ValueError("DIRECTION_TRAINING_DATES")
    x=np.concatenate([days[i][np.isfinite(days[i][:,col])][:,cols] for i in indices])
    y=np.concatenate([(days[i][np.isfinite(days[i][:,col]),col]>0).astype(float) for i in indices])
    n=len(y)
    if n<1000 or len(np.unique(y))!=2 or not np.isfinite(x).all():
        raise ValueError("DIRECTION_TRAINING_SAMPLE")
    mu=x.mean(axis=0)
    std=x.std(axis=0)
    std=np.where(std<1e-10,1.,std)
    z=np.column_stack(((x-mu)/std,np.ones(n)))
    del x
    w=np.zeros(z.shape[1])
    w[-1]=np.log(y.mean()/(1-y.mean()))
    reg=np.full(len(w),PENALTY)
    reg[-1]=0
    def loss(v):
        a=z@v
        return float(np.mean(np.logaddexp(0,a)-y*a)+.5*np.dot(reg*v,v))
    current=loss(w)
    for iteration in range(30):
        p=sigmoid(z@w)
        g=z.T@(p-y)/n+reg*w
        if np.max(np.abs(g))<1e-8:
            break
        H=z.T@(z*(p*(1-p))[:,None])/n+np.diag(reg)
        step=np.linalg.solve(H,g)
        for k in range(20):
            new=w-step/(2**k)
            value=loss(new)
            if np.isfinite(value) and value<current:
                w,current=new,value
                break
        else:
            raise ValueError("DIRECTION_LINE_SEARCH")
    else:
        raise ValueError("DIRECTION_NONCONVERGENCE")
    return (mu,std,w[:-1],float(w[-1]),n,len(indices)),indices[-1],iteration

def intercept_offset(p,y):
    p,y=np.asarray(p,float),np.asarray(y,float)
    if p.ndim!=1 or p.shape!=y.shape or len(p)<1000 or not np.isfinite(p).all() or not np.isin(y,(0,1)).all() or len(np.unique(y))!=2:
        raise ValueError("DIRECTION_CALIBRATION_SAMPLE")
    base=float((y.sum()+1)/(len(y)+2))
    lo,hi=-60.,60.
    if not sigmoid(p+lo).mean()<base<sigmoid(p+hi).mean():
        raise ValueError("DIRECTION_OFFSET_BOUND")
    for _ in range(64):
        mid=(lo+hi)/2
        if sigmoid(p+mid).mean()<base:
            lo=mid
        else:
            hi=mid
    return (lo+hi)/2,base

def auc(p,y):
    p,y=np.asarray(p,float),np.asarray(y,float)
    if p.ndim!=1 or p.shape!=y.shape or not np.isfinite(p).all() or not np.isin(y,(0,1)).all():
        raise ValueError("DIRECTION_AUC")
    pos=int(y.sum())
    neg=len(y)-pos
    if not pos or not neg:
        return None
    _,ids=np.unique(p,return_inverse=True)
    n=np.bincount(ids)
    a=np.bincount(ids,weights=y,minlength=len(n))
    b=n-a
    return float(np.dot(a,np.cumsum(b)-.5*b)/(pos*neg))

def evaluate(days,calendar,h,cols):
    start=next(i for i,d in enumerate(calendar) if d.startswith("2025"))
    split=next(i for i,d in enumerate(calendar) if d.startswith("2026"))
    cal=schedule(days,start,split,h)
    test=schedule(days,split,len(calendar),h)
    if min(len(cal),len(test))<5:
        raise ValueError("DIRECTION_WINDOWS")
    model,last,iterations=fit_direction(days,start,h,cols)
    cp,cy,cm=collect(days,cal,model,h,cols)
    offset,base=intercept_offset(cp,cy)
    tp,ty,tm=collect(days,test,model,h,cols)
    raw=sigmoid(tp)
    pred=sigmoid(tp+offset)
    baseline=np.full(len(ty),base)
    rm,pm,bm=metrics(raw,ty),metrics(pred,ty),metrics(baseline,ty)
    col=15+(5,20).index(h)
    windows=[]
    for i in test:
        a=days[i]
        logits=scores(model,a,cols)
        valid=np.isfinite(a[:,col])
        y=(a[valid,col]>0).astype(float)
        p=sigmoid(logits[valid]+offset)
        row={"signal_date":calendar[i],"exit_date":calendar[i+h],"labeled":len(y),"missing":int((~valid).sum()),"auc":auc(p,y)}
        if len(y):
            row["brier_improvement"]=float(np.mean((base-y)**2-(p-y)**2))
        else:
            row["brier_improvement"]=None
        windows.append(row)
    if sum(r["labeled"] for r in windows)!=len(ty) or sum(r["missing"] for r in windows)!=tm:
        raise ValueError("DIRECTION_WINDOW_CONSERVATION")
    improvements=[r["brier_improvement"] for r in windows if r["brier_improvement"] is not None]
    au=[r["auc"] for r in windows if r["auc"] is not None]
    return {"horizon":h,"training_rows":model[-2],"training_dates":model[-1],"last_training_exit":calendar[last+h],
            "optimization_iterations":iterations,"calibration_windows":len(cal),"calibration_last_exit":calendar[cal[-1]+h],
            "calibration_labeled_rows":len(cy),"calibration_missing_labels":cm,"test_windows":len(test),
            "test_first_signal":calendar[test[0]],"test_last_exit":calendar[test[-1]+h],
            "test_labeled_rows":len(ty),"test_missing_labels":tm,"calibration_base_up_fraction":base,
            "raw_test_metrics":rm,"calibrated_test_metrics":pm,"constant_baseline_test_metrics":bm,
            "brier_skill":1-pm["brier"]/bm["brier"],"log_loss_improvement":bm["log_loss"]-pm["log_loss"],
            "pooled_auc":auc(tp,ty),"mean_window_auc":float(np.mean(au)) if au else None,
            "mean_window_brier_improvement":float(np.mean(improvements)) if improvements else None,
            "windows_beating_baseline":sum(v>0 for v in improvements),"windows_with_labels":len(improvements),
            "window_diagnostics":windows}

def run(root,calendar,key):
    panel=Panel(calendar)
    proof=join_run(root,calendar,key,on_lag1=panel.receive)
    days,meta=panel.finish(proof)
    results=[{"model":name,**evaluate(days,calendar,h,cols)} for h in (5,20) for name,cols in MODELS.items()]
    return {"status":"DIRECT_DIRECTION_CLASSIFICATION_RESEARCH_COMPLETE",**meta,"results":results,
            "classifier":"fixed L2 logistic regression, standardized ranked features, unpenalized intercept",
            "penalty_on_mean_loss":PENALTY,"calibration":"2025 intercept-only correction to smoothed base rate",
            "target":"strictly positive raw next-open to horizon-close return before costs",
            "training_before_2025":True,"calibration_year":2025,"diagnostic_test_year":2026,
            "purged_label_maturity":True,"nonoverlapping_calibration_and_test_windows":True,
            "historical_test_previously_examined":True,"true_prospective_holdout":False,
            "missing_labels_not_imputed":True,"cross_stock_dependence_not_independent_samples":True,
            "survivorship_bias_present":True,"historical_publication_time_verified":False,
            "raw_price_labels_not_total_return":True,"model_fit_runs":4,"hyperparameter_search_runs":0,
            "model_artifacts_persisted":0,"new_predictions_issued":0,"approved_training_rows":0,
            "production_neon_writes":0,"line_messages_sent":0,"http_requests":0,
            "model_release":"BLOCKED","trade_authorized":False}

def main():
    p=argparse.ArgumentParser(description=__doc__)
    for n in ("root","calendar-supplement","vault","output"):
        p.add_argument("--"+n,type=Path,required=True)
    a=p.parse_args()
    if (a.output.parent.resolve()!=a.root.resolve() or a.output.suffix!=".json" or a.output.exists()
        or a.output.is_symlink() or any(_is_reparse(x) for x in (a.root,*a.root.parents))):
        raise ValueError("DIRECTION_OUTPUT")
    calendar=load_frozen_calendar(a.root,a.calendar_supplement)
    if calendar[-1]!="2026-11-27":
        raise ValueError("DIRECTION_REFERENCE")
    from scripts.twse_archive_key_vault import load_archive_key_hex
    key=load_archive_key_hex(a.vault)
    try:
        r=run(a.root,calendar,key)
    finally:
        del key
    write_json(a.output,r)
    print(json.dumps({**r,"results":[{k:v for k,v in x.items() if k!="window_diagnostics"} for x in r["results"]]},indent=2,allow_nan=False))

if __name__=="__main__":
    main()
