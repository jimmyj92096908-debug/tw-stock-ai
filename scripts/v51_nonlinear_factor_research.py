"""Fixed quadratic Ridge and rank ensemble on the same authenticated panel."""
import argparse
from collections import Counter
import json
import math
from pathlib import Path
import numpy as np
from scripts.v51_integrated_ridge_research import load_joined,fit,MODELS
from scripts.v51_paired_ridge_research import HORIZONS,ic,ranks
from scripts.v51_adaptive_ridge_research import net
from scripts.v51_issuer_depth import load_frozen_calendar

LAMBDA=100.
NAMES=("ridge18","ridge21","quadratic21","equal_rank_ensemble21")
# Include squares and unique interactions, 21 main effects + 231 terms.
I,J=np.triu_indices(21)

def expand(x):
    x=np.asarray(x,dtype=float)
    if x.ndim!=2 or x.shape[1]!=21 or not np.isfinite(x).all():
        raise ValueError("QUADRATIC_INPUT")
    return np.column_stack((x,x[:,I]*x[:,J]))

def fit_quadratic(days,start,h):
    col=21+HORIZONS.index(h)
    blocks=[a[np.isfinite(a[:,col])] for i,a in sorted(days.items()) if i+h<start]
    blocks=[a for a in blocks if len(a)]
    n=sum(len(a) for a in blocks)
    if len(blocks)<8 or n<1000:
        return None
    x=expand(np.concatenate([a[:,:21] for a in blocks]))
    y=np.clip(np.concatenate([a[:,col] for a in blocks]),-.5,.5)
    mean=x.mean(axis=0)
    std=x.std(axis=0)
    std=np.where(std<1e-10,1.,std)
    z=(x-mean)/std
    w=np.linalg.solve(z.T@z+LAMBDA*np.eye(z.shape[1]),z.T@(y-y.mean()))
    if not np.isfinite(w).all():
        raise ValueError("NONFINITE_QUADRATIC_FIT")
    return mean,std,w,float(y.mean()),n,len(blocks)

def predict(x,model):
    mean,std,w,b,n,nd=model
    v=(x-mean)/std@w+b
    if not np.isfinite(v).all():
        raise ValueError("NONFINITE_SCORE")
    return v

def ensemble(a,b):
    if a.ndim!=1 or a.shape!=b.shape or not len(a) or not np.isfinite(a).all() or not np.isfinite(b).all():
        raise ValueError("ENSEMBLE_INPUT")
    # Equal rank weight, no tuning or outcome-dependent model weights.
    return (ranks(a)+ranks(b)+1-len(a))/len(a)

def avg(x):
    return float(np.mean(x)) if len(x) else None

def evaluate(days,calendar,start,end,h):
    m18=fit(days,start,h,MODELS["technical_fundamental18"])
    m21=fit(days,start,h,MODELS["integrated21"])
    mq=fit_quadratic(days,start,h)
    if any(m is None for m in (m18,m21,mq)):
        return {"status":"INSUFFICIENT_TRAINING"}
    if not m18[-2:]==m21[-2:]==mq[-2:]:
        raise ValueError("TRAIN_COHORT_MISMATCH")
    scheduled=[]
    for i in sorted(days):
        if start<=i and i+h<end and (not scheduled or i>scheduled[-1]+h):
            scheduled.append(i)
    col=21+HORIZONS.index(h)
    counts={k:Counter() for k in NAMES}
    scores={k:[] for k in NAMES}
    gross={k:[] for k in NAMES}
    excess={k:[] for k in NAMES}
    windows=[]
    for i in scheduled:
        a=days[i]
        y=a[:,col]
        valid=np.isfinite(y)
        p18=predict(a[:,MODELS["technical_fundamental18"]],m18)
        p21=predict(a[:,:21],m21)
        pq=predict(expand(a[:,:21]),mq)
        row={"signal":calendar[i],"exit":calendar[i+h],"cohort_rows":len(y),
             "missing_labels":int((~valid).sum()),"models":{}}
        for k,p in zip(NAMES,(p18,p21,pq,ensemble(p21,pq))):
            c=counts[k]
            selected=np.argsort(-p,kind="stable")[:max(1,math.ceil(len(y)*.2))]
            c["prediction_rows"]+=len(y)
            c["missing_labels"]+=int((~valid).sum())
            c["selected_rows"]+=len(selected)
            c["selected_missing_labels"]+=int((~valid[selected]).sum())
            v=ic(p[valid],y[valid])
            if v is not None:
                scores[k].append(v)
            d={"rank_ic":v,"selected_missing_labels":int((~valid[selected]).sum())}
            if valid.all():
                c["complete_windows"]+=1
                g=float(y[selected].mean())
                ex=g-float(y.mean())
                gross[k].append(g)
                excess[k].append(ex)
                d.update(raw_gross=g,raw_excess=ex,net_10bps_each_way=net(g,10))
            else:
                c["incomplete_windows"]+=1
            row["models"][k]=d
        windows.append(row)
    return {"status":"EXPLORATORY_NONLINEAR_FIT_COMPLETE","scheduled_windows":len(scheduled),
            "training_rows":m21[-2],"training_dates":m21[-1],
            "models":{k:{"counts":dict(counts[k]),"ic_windows":len(scores[k]),
                         "mean_rank_ic":avg(scores[k]),
                         "positive_ic_fraction":avg([v>0 for v in scores[k]]),
                         "mean_raw_gross_complete_windows":avg(gross[k]),
                         "mean_raw_excess_complete_windows":avg(excess[k]),
                         "mean_net_10bps_each_way_complete_windows":avg([net(g,10) for g in gross[k]]),
                         "worst_net_10bps_each_way_complete_window":min([net(g,10) for g in gross[k]],default=None)}
                      for k in NAMES},"windows":windows}

PINNED={
    ("2025",5):(11,18142,23,-.005195286255688909,-.02785570828172098,4),
    ("2025",20):(8,18099,23,.007391397216745296,-.0149462479523113,1),
    ("2026",5):(11,27598,35,-.05713733458671683,-.05936996585939346,10),
    ("2026",20):(7,27524,35,-.021426596255931577,-.03267742947923732,6),
}

def run(root,calendar,key):
    days,meta=load_joined(root,calendar,key)
    if (meta["experiment_rows"]!=37732 or meta["experiment_dates"]!=47
        or meta["joined_counts"]!={"twse":24162,"tpex":13570}
        or meta["unmatched_complete_panel_rows"]!=693
        or meta["panel_dispositions"]!={"complete_extra_factors":38425,"missing_extra_factor":24866}):
        raise ValueError("PINNED_JOIN")
    results=[]
    for year in ("2025","2026"):
        start=next(i for i,d in enumerate(calendar) if d.startswith(year))
        end=max(i for i,d in enumerate(calendar) if d.startswith(year))+1
        for h in HORIZONS:
            r=evaluate(days,calendar,start,end,h)
            nw,n,nd,ic18,ic21,complete=PINNED[year,h]
            if (r["status"]!="EXPLORATORY_NONLINEAR_FIT_COMPLETE"
                or (r["scheduled_windows"],r["training_rows"],r["training_dates"])!=(nw,n,nd)
                or any(abs(r["models"][k]["mean_rank_ic"]-v)>1e-8 for k,v in (("ridge18",ic18),("ridge21",ic21)))
                or any(v["counts"].get("complete_windows",0)!=complete for v in r["models"].values())):
                raise ValueError("BASELINE_DRIFT")
            results.append({"year":year,"horizon":h,**r})
    return {"status":"NONLINEAR_FACTOR_EXPLORATORY_REPLAY_COMPLETE",**meta,
            "results":results,"quadratic_features":252,"quadratic_lambda":LAMBDA,
            "linear_lambda":2,"ensemble_weights":[.5,.5],"annual_baselines_reproduced":True,
            "training_labels_exit_strictly_before_test":True,
            "same_complete_feature_cohort":True,"predictions_not_filtered_by_future_labels":True,
            "no_hyperparameter_search":True,"no_policy_selected_for_release":True,
            "complete_case_ic_subject_to_missing_label_bias":True,
            "complete_window_returns_subject_to_selection_bias":True,
            "raw_price_labels_only":True,"historical_point_in_time_verified":False,
            "survivorship_bias_present":True,"test_years_previously_examined":True,
            "true_prospective_holdout":False,"cost_scenario_not_actual_execution":True,
            "approved_training_rows":0,"approved_total_return_rows":0,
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
