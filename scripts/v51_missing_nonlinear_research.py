"""Joint missingness/nonlinear ablation with paired date sensitivity; research only."""
import argparse
from collections import Counter
import json
import math
from pathlib import Path
import numpy as np
from scripts.v51_missing_aware_research import load_joined,fit
from scripts.v51_paired_ridge_research import HORIZONS,ic
from scripts.v51_nonlinear_factor_research import ensemble,predict
from scripts.v51_adaptive_ridge_research import net
from scripts.v51_issuer_depth import load_frozen_calendar

LAMBDA=100.
NAMES=("ridge21","ridge27","quadratic21","quadratic27","equal_rank_ensemble27")
PINNED={
    ("2025",5):(11,29412,24,.000229345739626858,-.003634647072857379,3),
    ("2025",20):(8,29346,24,-.04393541701637067,-.04129765614809608,1),
    ("2026",5):(11,44883,36,-.04175823162279286,-.028258720355011313,10),
    ("2026",20):(7,44761,36,-.03363844557303541,-.019164339977761576,6),
}

def expand(x):
    if x.ndim!=2 or x.shape[1] not in (21,27) or not np.isfinite(x).all():
        raise ValueError("FEATURE_INPUT")
    i,j=np.triu_indices(x.shape[1])
    return np.column_stack((x,x[:,i]*x[:,j]))

def fit_quadratic(days,start,h,width):
    if width not in (21,27):
        raise ValueError("WIDTH")
    col=27+HORIZONS.index(h)
    blocks=[a[np.isfinite(a[:,col])] for i,a in sorted(days.items()) if i+h<start]
    blocks=[a for a in blocks if len(a)]
    n=sum(len(a) for a in blocks)
    if len(blocks)<8 or n<1000:
        return None
    x=expand(np.concatenate([a[:,:width] for a in blocks]))
    y=np.clip(np.concatenate([a[:,col] for a in blocks]),-.5,.5)
    mean=x.mean(axis=0)
    std=x.std(axis=0)
    std=np.where(std<1e-10,1.,std)
    z=(x-mean)/std
    w=np.linalg.solve(z.T@z+LAMBDA*np.eye(z.shape[1]),z.T@(y-y.mean()))
    if not np.isfinite(w).all():
        raise ValueError("FIT")
    return mean,std,w,float(y.mean()),n,len(blocks)

def avg(a):
    return float(np.mean(a)) if len(a) else None

def sensitivity(deltas):
    # Paired by date, not individual stocks. Descriptive, not a confidence interval.
    n=len(deltas)
    if not n:
        return {"paired_windows":0,"mean_delta":None,"positive_fraction":None,
                "leave_one_date_out_mean_range":None}
    leave=[(sum(deltas)-d)/(n-1) for d in deltas] if n>1 else []
    return {"paired_windows":n,"mean_delta":avg(deltas),
            "positive_fraction":avg([d>0 for d in deltas]),
            "leave_one_date_out_mean_range":[min(leave),max(leave)] if leave else None}

def compare(days,calendar,start,end,h):
    models=[fit(days,start,h,list(range(w))) for w in (21,27)]+[
        fit_quadratic(days,start,h,w) for w in (21,27)]
    if any(m is None for m in models):
        return {"status":"INSUFFICIENT_TRAINING"}
    if len({m[-2:] for m in models})!=1:
        raise ValueError("TRAIN_COHORT")
    col=27+HORIZONS.index(h)
    dates=[]
    for i in sorted(days):
        if start<=i and i+h<end and (not dates or i>dates[-1]+h):
            dates.append(i)
    counts={k:Counter() for k in NAMES}
    windows=[]
    for i in dates:
        a=days[i]
        y=a[:,col]
        valid=np.isfinite(y)
        scores=[predict(x,m) for x,m in zip(
            (a[:,:21],a[:,:27],expand(a[:,:21]),expand(a[:,:27])),models)]
        scores.append(ensemble(scores[1],scores[3]))
        row={"signal":calendar[i],"exit":calendar[i+h],"cohort_rows":len(y),
             "missing_labels":int((~valid).sum()),"models":{}}
        for k,p in zip(NAMES,scores):
            c=counts[k]
            selected=np.argsort(-p,kind="stable")[:max(1,math.ceil(len(y)*.2))]
            c["prediction_rows"]+=len(y)
            c["missing_labels"]+=int((~valid).sum())
            c["selected_rows"]+=len(selected)
            c["selected_missing_labels"]+=int((~valid[selected]).sum())
            c["selected_with_missing_fundamental"]+=int(np.any(a[selected,21:27]>0,axis=1).sum())
            d={"rank_ic":ic(p[valid],y[valid]),"selected_missing_labels":int((~valid[selected]).sum())}
            if valid.all():
                c["complete_windows"]+=1
                gross=float(y[selected].mean())
                d.update(net_scenario=net(gross,10),raw_excess=gross-float(y.mean()))
            else:
                c["incomplete_windows"]+=1
            row["models"][k]=d
        windows.append(row)
    out={}
    for k in NAMES:
        rows=[r["models"][k] for r in windows]
        scores=[r["rank_ic"] for r in rows if r["rank_ic"] is not None]
        returns=[r["net_scenario"] for r in rows if "net_scenario" in r]
        out[k]={"counts":dict(counts[k]),"ic_windows":len(scores),"mean_rank_ic":avg(scores),
                "mean_net_scenario_complete_windows":avg(returns),
                "worst_net_scenario_complete_window":min(returns,default=None),
                "mean_raw_excess_complete_windows":avg([r["raw_excess"] for r in rows if "raw_excess" in r])}
    pairs=[]
    for a,b in (("ridge27","ridge21"),("quadratic21","ridge21"),
                ("quadratic27","ridge27"),("quadratic27","quadratic21"),
                ("equal_rank_ensemble27","ridge27")):
        rows=[(w["models"][a],w["models"][b]) for w in windows]
        pairs.append({"candidate":a,"reference":b,
            "rank_ic_delta":sensitivity([x["rank_ic"]-y["rank_ic"] for x,y in rows
                                         if x["rank_ic"] is not None and y["rank_ic"] is not None]),
            "net_scenario_delta":sensitivity([x["net_scenario"]-y["net_scenario"] for x,y in rows
                                               if "net_scenario" in x and "net_scenario" in y])})
    return {"status":"JOINT_NONLINEAR_FIT_COMPLETE","scheduled_windows":len(dates),
            "training_rows":models[0][-2],"training_dates":models[0][-1],
            "models":out,"paired_date_sensitivity":pairs,"windows":windows}

def run(root,calendar,key):
    days,meta=load_joined(root,calendar,key)
    results=[]
    for year in ("2025","2026"):
        start=next(i for i,d in enumerate(calendar) if d.startswith(year))
        end=max(i for i,d in enumerate(calendar) if d.startswith(year))+1
        for h in HORIZONS:
            r=compare(days,calendar,start,end,h)
            nw,n,nd,i21,i27,complete=PINNED[year,h]
            if (r["status"]!="JOINT_NONLINEAR_FIT_COMPLETE" or
                (r["scheduled_windows"],r["training_rows"],r["training_dates"])!=(nw,n,nd) or
                any(r["models"][k]["mean_rank_ic"] is None or
                    abs(r["models"][k]["mean_rank_ic"]-v)>1e-8
                    for k,v in (("ridge21",i21),("ridge27",i27))) or
                any(v["counts"].get("complete_windows",0)!=complete for v in r["models"].values())):
                raise ValueError("BASELINE_DRIFT")
            results.append({"year":year,"horizon":h,**r})
    return {**meta,"status":"MISSING_NONLINEAR_EXPLORATORY_REPLAY_COMPLETE",
            "results":results,"quadratic_widths":[252,405],"quadratic_lambda":LAMBDA,
            "linear_lambda":2,"ensemble_weights":[.5,.5],
            "missing_aware_linear_baselines_reproduced":True,
            "paired_date_sensitivity_not_confidence_interval":True,
            "no_hyperparameter_search":True,"no_policy_selected_for_release":True,
            "model_release":"BLOCKED"}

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
