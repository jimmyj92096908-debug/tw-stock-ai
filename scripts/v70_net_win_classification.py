"""Cost-aware binary classification with pre-2025 chronological calibration.
Retrospective raw-price research, not a deployable model or validated probability.
"""
import argparse
import hashlib
import json
import math
from pathlib import Path
import numpy as np
from scripts.v68_partial_position_research import position_stats,aggregate,require
from scripts.v51_adaptive_ridge_research import net
from scripts.v51_expanded_chip_fixed_research import Panel,TOTAL,FEATURE_SHA
from scripts.v51_expanded_chip_join import run as join_run
from scripts.v51_probability_calibration import schedule,metrics
from scripts.v51_issuer_depth import load_frozen_calendar
from scripts.v51_continuation_seed import _is_reparse

SLIP=10
LAMBDA=2.
EPS=1e-12
CUTOFF="2024-07-01"
FRACTIONS=(.05,.10,.20)
THRESHOLDS=(.60,.70,.80)
COLS=list(range(15))

def sigmoid(z):
    z=np.asarray(z,float)
    return np.clip(np.exp(-np.logaddexp(0.,-z)),EPS,1-EPS)

def target(y):
    y=np.asarray(y,float)
    require(np.isfinite(y).all() and np.all(y>-1),"TARGET_INPUT")
    return (net(y,SLIP)>0).astype(float)

def samples(days,lo,hi,h):
    require(h in (5,20) and 0<=lo<hi,"SAMPLE_PERIOD")
    col=15+(5,20).index(h)
    blocks=[]
    indices=[]
    for i,a in sorted(days.items()):
        if lo<=i and i+h<hi:
            require(a.ndim==2 and a.shape[1]==17 and not np.isinf(a[:,col]).any(),"SAMPLE_SHAPE")
            v=np.isfinite(a[:,col])
            if v.any():
                blocks.append(a[v])
                indices.append(i)
    require(len(indices)>=60 and sum(map(len,blocks))>=1000,"SAMPLE_SIZE")
    x=np.concatenate([a[:,COLS] for a in blocks])
    y=target(np.concatenate([a[:,col] for a in blocks]))
    require(np.isfinite(x).all() and len(np.unique(y))==2,"SAMPLE_CLASSES")
    return x,y,indices

def objective(x,y,beta):
    z=x@beta
    return float(np.sum(np.logaddexp(0.,z)-y*z)+.5*LAMBDA*np.dot(beta[1:],beta[1:]))

def fit_logistic(x,y):
    x,y=np.asarray(x,float),np.asarray(y,float)
    require(x.ndim==2 and y.shape==(len(x),) and len(x)>1 and
            np.isfinite(x).all() and np.isin(y,(0,1)).all() and len(np.unique(y))==2,"FIT_INPUT")
    mu=x.mean(axis=0)
    std=x.std(axis=0)
    std=np.where(std<1e-10,1.,std)
    z=np.column_stack((np.ones(len(x)),(x-mu)/std))
    b=np.zeros(z.shape[1])
    penalty=np.diag([0.]+[LAMBDA]*x.shape[1])
    converged=False
    for iteration in range(30):
        p=sigmoid(z@b)
        g=z.T@(p-y)+penalty@b
        if np.max(np.abs(g))/len(y)<1e-9:
            converged=True
            break
        w=p*(1-p)
        step=np.linalg.solve(z.T@(z*w[:,None])+penalty,g)
        old=objective(z,y,b)
        rate=1.
        for _ in range(30):
            candidate=b-rate*step
            if objective(z,y,candidate)<=old:
                b=candidate
                break
            rate*=.5
        else:
            raise ValueError("FIT_LINE_SEARCH")
    require(converged and np.isfinite(b).all(),"FIT_CONVERGENCE")
    return mu,std,b,iteration

def logits(model,x):
    mu,std,b,_=model
    p=(x-mu)/std@b[1:]+b[0]
    require(np.isfinite(p).all(),"LOGIT_INPUT")
    return p

def calibrate_offset(z,y):
    z,y=np.asarray(z,float),np.asarray(y,float)
    require(z.ndim==1 and z.shape==y.shape and len(z)>1 and np.isfinite(z).all()
            and np.isin(y,(0,1)).all() and len(np.unique(y))==2,"CALIBRATION_INPUT")
    # Only intercept calibration; preserve ranking and avoid sparse-bin overfitting.
    base=float(y.mean())
    lo,hi=-float(np.max(z))-40.,-float(np.min(z))+40.
    for _ in range(70):
        mid=(lo+hi)/2
        if sigmoid(z+mid).mean()<base:
            lo=mid
        else:
            hi=mid
    offset=(lo+hi)/2
    require(abs(float(sigmoid(z+offset).mean())-base)<1e-10,"CALIBRATION_PARITY")
    return offset,base

def select(p):
    p=np.asarray(p,float)
    require(p.ndim==1 and len(p)>=10 and np.isfinite(p).all() and
            np.all((p>0)&(p<1)),"PROBABILITY_INPUT")
    order=np.argsort(-p,kind="stable")
    return {**{f"top_{int(f*100)}":order[:math.ceil(len(p)*f)] for f in FRACTIONS},
            **{f"p_ge_{int(t*100)}":order[p[order]>=t] for t in THRESHOLDS}}

def empty_stats():
    return {"selected":0,"known":0,"missing":0,"wins":0,"losses":0,"zero":0,
            "gain_sum":0.,"loss_abs_sum":0.,"net_sum":0.}

def summarize_group(rows):
    active=[r for r in rows if r["selected"]]
    if not active:
        return {**empty_stats(),"active_windows":0,"scheduled_windows":len(rows),
                "known_fraction":None,"known_only_net_win_fraction":None,
                "all_selected_net_win_fraction_lower":None,
                "all_selected_net_win_fraction_upper":None,"known_only_mean_net":None,
                "known_only_unweighted_profit_factor":None}
    return {**aggregate(active),"active_windows":len(active),"scheduled_windows":len(rows)}

def evaluate(days,calendar,h,model,offset,base,lo,hi):
    rows=[]
    probs=[]
    labels=[]
    for i in schedule(days,lo,hi,h):
        a=days[i]
        y=a[:,15+(5,20).index(h)]
        p=sigmoid(logits(model,a[:,COLS])+offset)
        v=np.isfinite(y)
        probs.append(p[v])
        labels.append(target(y[v]))
        groups=select(p)
        rows.append({"signal_date":calendar[i],"exit_date":calendar[i+h],
                     "cohort_rows":len(y),"cohort_missing":int((~v).sum()),
                     "groups":{k:position_stats(y,idx,SLIP) if len(idx) else empty_stats()
                               for k,idx in groups.items()}})
    require(bool(rows),"EMPTY_EVALUATION")
    p,y=np.concatenate(probs),np.concatenate(labels)
    m=metrics(p,y)
    constant=metrics(np.full(len(y),base),y)
    return {"scheduled_windows":len(rows),"probability_metrics":m,
            "pre2025_calibration_base_rate_metrics":constant,
            "brier_skill_vs_constant":1-m["brier"]/constant["brier"] if constant["brier"]>0 else None,
            "groups":{k:summarize_group([r["groups"][k] for r in rows]) for k in rows[0]["groups"]},
            "window_records":rows}

def run(root,supplement,key):
    calendar=load_frozen_calendar(root,supplement)
    require(calendar[-1]=="2026-11-27","CALENDAR_END")
    panel=Panel(calendar)
    proof=join_run(root,calendar,key,on_lag1=panel.receive)
    days,meta=panel.finish(proof)
    require(meta["research_rows"]==TOTAL and meta["keyed_feature_sha256"]==FEATURE_SHA
            and meta["small_cohort_excluded_rows"]==0,"PANEL_SCOPE")
    cut=next(i for i,d in enumerate(calendar) if d>=CUTOFF)
    start=next(i for i,d in enumerate(calendar) if d.startswith("2025"))
    split=next(i for i,d in enumerate(calendar) if d.startswith("2026"))
    out=[]
    for h in (5,20):
        x,y,idx=samples(days,0,cut,h)
        model=fit_logistic(x,y)
        train_n=len(y)
        del x,y
        x,y,cidx=samples(days,cut,start,h)
        offset,base=calibrate_offset(logits(model,x),y)
        require(max(idx)+h<cut<=min(cidx) and max(cidx)+h<start,"CHRONOLOGY")
        payload={"horizon":h,"cut":calendar[cut],"mu":model[0].tolist(),
                 "std":model[1].tolist(),"beta":model[2].tolist(),"offset":offset}
        digest=hashlib.sha256(json.dumps(payload,sort_keys=True,separators=(",",":"),allow_nan=False).encode()).hexdigest()
        training={"training_rows":train_n,"training_dates":len(idx),"last_training_exit":calendar[max(idx)+h],
                  "calibration_rows":len(y),"calibration_dates":len(cidx),
                  "first_calibration_signal":calendar[min(cidx)],"last_calibration_exit":calendar[max(cidx)+h],
                  "calibration_net_win_fraction":base,"iterations":model[3],"coefficient_sha256":digest}
        del x,y
        for year,lo,hi in ((2025,start,split),(2026,split,len(calendar))):
            out.append({"year":year,"horizon":h,**training,**evaluate(days,calendar,h,model,offset,base,lo,hi)})
    return {"status":"V70_NET_WIN_CLASSIFICATION_RESEARCH_COMPLETE",**meta,
            "results":out,"target":"raw price proportional net return > 0 at 10 bps per side",
            "training_cutoff":CUTOFF,"fixed_l2":LAMBDA,"calibration_method":"intercept only, pre-2025",
            "model_fit_runs":2,"calibration_fit_runs":2,"no_hyperparameter_search":True,
            "no_winner_or_threshold_selected":True,"historical_years_previously_examined":True,
            "different_training_cutoff_from_v69":True,"true_prospective_holdout":False,
            "raw_price_not_total_return":True,"historical_publication_time_verified":False,
            "survivorship_bias_present":True,"no_imputation_or_replacement":True,
            "no_portfolio_performance_claim":True,"approved_training_rows":0,
            "approved_total_return_rows":0,"model_release":"BLOCKED","trade_authorized":False,
            "http_requests":0,"production_neon_writes":0,"line_messages_sent":0}

def main():
    p=argparse.ArgumentParser(description=__doc__)
    for n in ("root","calendar-supplement","vault","output"):
        p.add_argument("--"+n,type=Path,required=True)
    a=p.parse_args()
    root,out=a.root.absolute(),a.output.absolute()
    require(out.parent==root and out.suffix==".json"
            and not any(_is_reparse(x) or not x.is_dir() or (x/".git").exists()
                        for x in (root,*root.parents)),"PRIVATE_OUTPUT_PATH")
    from scripts.twse_archive_key_vault import load_archive_key_hex
    key=load_archive_key_hex(a.vault)
    try:
        result=run(root,a.calendar_supplement.absolute(),key)
    finally:
        del key
    with out.open("x",encoding="utf-8") as f:
        json.dump(result,f,ensure_ascii=False,indent=2,allow_nan=False)
    print(json.dumps({**result,"results":[{k:v for k,v in r.items() if k!="window_records"}
                     for r in result["results"]]},indent=2,allow_nan=False))

if __name__=="__main__":
    main()
