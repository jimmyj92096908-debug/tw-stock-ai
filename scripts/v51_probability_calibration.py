"""Purged chronological raw-price direction calibration research; aggregate only."""
import argparse
import json
import math
from pathlib import Path
import numpy as np
from scripts.v51_daily_chip_research import fit,MODELS
from scripts.v51_expanded_chip_fixed_research import Panel
from scripts.v51_expanded_chip_join import run as join_run
from scripts.v51_issuer_depth import load_frozen_calendar
from scripts.v51_issuer_3416_cash_capture import write_json
from scripts.v51_full_scope_technical import _is_reparse

BINS=10
EPS=1e-12

def schedule(days,start,end,h):
    if h not in (5,20) or not 0<=start<end:
        raise ValueError("CALIBRATION_PERIOD")
    out=[]
    for i in sorted(days):
        if start<=i and i+h<end and (not out or i>out[-1]+h):
            out.append(i)
    return out

def scores(model,x,cols):
    mu,std,w,b,_,_=model
    p=(x[:,cols]-mu)/std@w+b
    if not np.isfinite(p).all():
        raise ValueError("CALIBRATION_SCORE")
    return p

def collect(days,indices,model,h,cols):
    col=15+(5,20).index(h)
    ps,ys=[],[]
    missing=0
    for i in indices:
        a=days[i]
        p=scores(model,a,cols)  # predict the full feature-eligible cohort before filtering labels
        valid=np.isfinite(a[:,col])
        missing+=int((~valid).sum())
        ps.append(p[valid])
        ys.append((a[valid,col]>0).astype(float))
    if not ps or sum(map(len,ps))==0:
        raise ValueError("CALIBRATION_NO_LABELS")
    return np.concatenate(ps),np.concatenate(ys),missing

def calibrate(p,y):
    p,y=np.asarray(p,float),np.asarray(y,float)
    if p.ndim!=1 or p.shape!=y.shape or len(p)<1000 or not np.isfinite(p).all() or not np.isin(y,(0,1)).all() or len(set(y))!=2:
        raise ValueError("CALIBRATION_SAMPLE")
    edges=np.unique(np.quantile(p,np.arange(1,BINS)/BINS))
    edges=edges[(edges>p.min())&(edges<p.max())]
    ids=np.searchsorted(edges,p,side="right")
    n=np.bincount(ids,minlength=len(edges)+1)
    pos=np.bincount(ids,weights=y,minlength=len(edges)+1)
    # Predeclared Laplace smoothing. No optimization on the test set.
    probs=(pos+1)/(n+2)
    if np.any(n<30):
        raise ValueError("CALIBRATION_SPARSE_BIN")
    return edges,probs,float((y.sum()+1)/(len(y)+2)),n

def predict(edges,probs,p):
    return probs[np.searchsorted(edges,p,side="right")]

def metrics(p,y):
    p,y=np.asarray(p,float),np.asarray(y,float)
    if p.ndim!=1 or p.shape!=y.shape or not len(p) or not np.isfinite(p).all() or np.any((p<=0)|(p>=1)) or not np.isin(y,(0,1)).all():
        raise ValueError("CALIBRATION_METRICS")
    log=float(-np.mean(y*np.log(p)+(1-y)*np.log1p(-p)))
    idx=np.minimum((p*10).astype(int),9)
    rows=[]
    for i in range(10):
        keep=idx==i
        n=int(keep.sum())
        if n:
            rows.append({"bin":i,"rows":n,"mean_probability":float(p[keep].mean()),"observed_up_fraction":float(y[keep].mean())})
    return {"rows":len(p),"brier":float(np.mean((p-y)**2)),"log_loss":log,
            "accuracy_at_0_5":float(np.mean((p>=.5)==y)),"mean_probability":float(p.mean()),
            "observed_up_fraction":float(y.mean()),
            "ece_10_fixed_probability_bins":sum(x["rows"]*abs(x["mean_probability"]-x["observed_up_fraction"]) for x in rows)/len(p),
            "reliability_bins":rows}

def experiment(days,calendar,h,cols):
    a=next(i for i,d in enumerate(calendar) if d.startswith("2025"))
    b=next(i for i,d in enumerate(calendar) if d.startswith("2026"))
    c=len(calendar)
    cal=schedule(days,a,b,h)
    test=schedule(days,b,c,h)
    if len(cal)<5 or len(test)<5:
        raise ValueError("CALIBRATION_TOO_FEW_WINDOWS")
    model=fit(days,a,h,cols)
    col=15+(5,20).index(h)
    eligible=[i for i,x in sorted(days.items()) if i+h<a and np.isfinite(x[:,col]).any()]
    if not eligible or eligible[-1]+h>=a or cal[-1]+h>=b or test[-1]+h>=c:
        raise ValueError("CALIBRATION_MATURITY")
    cp,cy,cm=collect(days,cal,model,h,cols)
    edges,probs,base,counts=calibrate(cp,cy)
    tp,ty,tm=collect(days,test,model,h,cols)
    result=metrics(predict(edges,probs,tp),ty)
    baseline=metrics(np.full(len(ty),base),ty)
    return {"horizon":h,"training_rows":model[-2],"training_dates":model[-1],
            "last_training_exit":calendar[eligible[-1]+h],
            "calibration_first_signal":calendar[cal[0]],"calibration_last_exit":calendar[cal[-1]+h],
            "test_first_signal":calendar[test[0]],"test_last_exit":calendar[test[-1]+h],
            "calibration_windows":len(cal),"test_windows":len(test),
            "calibration_labeled_rows":len(cy),"calibration_missing_labels":cm,
            "test_labeled_rows":len(ty),"test_missing_labels":tm,
            "effective_score_bins":len(probs),"calibration_bin_counts":counts.tolist(),
            "calibration_base_up_fraction_smoothed":base,"test_metrics":result,"constant_baseline_test_metrics":baseline,
            "brier_skill_vs_calibration_base":1-result["brier"]/baseline["brier"] if baseline["brier"]>0 else None,
            "log_loss_improvement_vs_calibration_base":baseline["log_loss"]-result["log_loss"]}

def run(root,calendar,key):
    p=Panel(calendar)
    proof=join_run(root,calendar,key,on_lag1=p.receive)
    days,meta=p.finish(proof)
    results=[]
    for h in (5,20):
        for name,cols in MODELS.items():
            results.append({"model":name,**experiment(days,calendar,h,cols)})
    return {"status":"CHRONOLOGICAL_DIRECTION_CALIBRATION_RESEARCH_COMPLETE",**meta,"results":results,
            "target":"raw next-session open to horizon-session close return strictly greater than zero, before costs",
            "fixed_ridge_lambda":2,"calibration_method":"calibration score quantile bins, Laplace smoothing",
            "training_before_2025":True,"calibration_year":2025,"test_year":2026,
            "purged_label_maturity":True,"nonoverlapping_calibration_and_test_windows":True,
            "missing_labels_excluded_not_imputed":True,"row_weighted_probability_metrics":True,
            "cross_stock_dependence_not_independent_samples":True,
            "historical_publication_time_verified":False,"survivorship_bias_present":True,
            "historical_test_year_previously_examined":True,"true_prospective_holdout":False,
            "raw_price_labels_not_total_return":True,"model_fit_runs":4,"hyperparameter_search_runs":0,
            "model_artifacts_persisted":0,"new_predictions_issued":0,"approved_training_rows":0,
            "production_neon_writes":0,"line_messages_sent":0,"http_requests":0,"model_release":"BLOCKED",
            "trade_authorized":False}

def main():
    p=argparse.ArgumentParser(description=__doc__)
    for n in ("root","calendar-supplement","vault","output"):
        p.add_argument("--"+n,type=Path,required=True)
    a=p.parse_args()
    if (a.output.parent.resolve()!=a.root.resolve() or a.output.suffix!=".json" or a.output.exists()
        or a.output.is_symlink() or any(_is_reparse(x) for x in (a.root,*a.root.parents))):
        raise ValueError("CALIBRATION_OUTPUT")
    calendar=load_frozen_calendar(a.root,a.calendar_supplement)
    if calendar[-1]!="2026-11-27":
        raise ValueError("CALIBRATION_REFERENCE")
    from scripts.twse_archive_key_vault import load_archive_key_hex
    key=load_archive_key_hex(a.vault)
    try:
        r=run(a.root,calendar,key)
    finally:
        del key
    write_json(a.output,r)
    print(json.dumps(r,indent=2,allow_nan=False))

if __name__=="__main__":
    main()
