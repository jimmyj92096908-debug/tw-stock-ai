"""Fixed net-payoff regression, matched V70 chronological split.
Raw-price research only: no promotion, trading, or post-outcome replacement.
"""
import argparse
import hashlib
import json
import math
from pathlib import Path
import numpy as np
from scripts.v70_net_win_classification import (
    CUTOFF, SLIP, FRACTIONS, COLS, empty_stats, summarize_group, target)
from scripts.v68_partial_position_research import position_stats, require
from scripts.v67_validation_research_bounds import read_local
from scripts.v51_adaptive_ridge_research import net
from scripts.v51_expanded_chip_fixed_research import Panel, TOTAL, FEATURE_SHA
from scripts.v51_expanded_chip_join import run as join_run
from scripts.v51_probability_calibration import schedule
from scripts.v51_issuer_depth import load_frozen_calendar
from scripts.v51_continuation_seed import _is_reparse

PARENT="v70-local-acceptance-20261202-155336-234.json"
EXPECTED={5:(273327,149510),20:(254129,130473)}
MODES=("linear15","quadratic135")
PAIRS=tuple((i,j) for i in range(15) for j in range(i,15))
LAMBDA=1000.
BATCH=8192
THRESHOLDS=(0.,.01,.02)

def expand(x,mode):
    x=np.asarray(x,float)
    require(x.ndim==2 and x.shape[1]==15 and np.isfinite(x).all()
            and mode in MODES,"FEATURE_INPUT")
    if mode=="linear15":
        return x
    return np.column_stack([x]+[x[:,i]*x[:,j] for i,j in PAIRS])

def samples(days,lo,hi,h):
    require(h in (5,20) and 0<=lo<hi,"SAMPLE_PERIOD")
    col=15+(5,20).index(h)
    blocks=[]
    indices=[]
    for i,a in sorted(days.items()):
        if lo<=i and i+h<hi:
            require(a.ndim==2 and a.shape[1]==17 and not np.isinf(a[:,col]).any(),"SAMPLE_SHAPE")
            valid=np.isfinite(a[:,col])
            if valid.any():
                blocks.append(a[valid])
                indices.append(i)
    require(len(indices)>=60 and sum(map(len,blocks))>=1000,"SAMPLE_SIZE")
    x=np.concatenate([a[:,COLS] for a in blocks])
    gross=np.concatenate([a[:,col] for a in blocks])
    target(gross)  # exact V70 raw-label eligibility and cost convention
    y=net(gross,SLIP)
    require(np.isfinite(x).all() and np.isfinite(y).all(),"SAMPLE_FINITE")
    return x,y,indices

def fit(x,y,mode):
    x,y=np.asarray(x,float),np.asarray(y,float)
    require(x.ndim==2 and x.shape[1]==15 and len(x)>1 and y.shape==(len(x),)
            and np.isfinite(y).all() and np.isfinite(x).all() and mode in MODES,"FIT_INPUT")
    n=len(y)
    d=15 if mode=="linear15" else 135
    sx=np.zeros(d)
    gram=np.zeros((d,d))
    xy=np.zeros(d)
    ym=float(y.mean())
    for i in range(0,n,BATCH):
        z=expand(x[i:i+BATCH],mode)
        sx+=z.sum(axis=0)
        gram+=z.T@z
        xy+=z.T@(y[i:i+BATCH]-ym)
    mu=sx/n
    centered=gram-n*np.outer(mu,mu)
    var=np.diag(centered)/n
    require(np.min(var)>-1e-8,"VARIANCE")
    std=np.sqrt(np.maximum(var,0))
    std=np.where(std<1e-8,1.,std)
    w=np.linalg.solve(centered/np.outer(std,std)+LAMBDA*np.eye(d),xy/std)
    require(np.isfinite(w).all(),"FIT_FINITE")
    return mu,std,w,ym

def predict(model,x,mode):
    mu,std,w,b=model
    x=np.asarray(x,float)
    require(x.ndim==2 and x.shape[1]==15,"PREDICT_INPUT")
    p=np.concatenate([(expand(x[i:i+BATCH],mode)-mu)/std@w+b
                      for i in range(0,len(x),BATCH)]) if len(x) else np.empty(0)
    require(np.isfinite(p).all(),"PREDICT_FINITE")
    return p

def calibration(pred,y):
    p,y=np.asarray(pred,float),np.asarray(y,float)
    require(p.ndim==1 and p.shape==y.shape and len(y)>0 and
            np.isfinite(p).all() and np.isfinite(y).all(),"CALIBRATION_INPUT")
    return float((y-p).mean()),float(y.mean())

def select(p):
    p=np.asarray(p,float)
    require(p.ndim==1 and len(p)>=10 and np.isfinite(p).all(),"RANK_INPUT")
    order=np.argsort(-p,kind="stable")
    return {**{f"top_{int(f*100)}":order[:math.ceil(len(p)*f)] for f in FRACTIONS},
            **{f"net_ge_{int(t*100)}pct":order[p[order]>=t] for t in THRESHOLDS}}

def errors(p,y,base):
    p,y=np.asarray(p,float),np.asarray(y,float)
    require(p.shape==y.shape and p.ndim==1 and len(y)>0 and
            np.isfinite(p).all() and np.isfinite(y).all() and math.isfinite(base),"ERROR_INPUT")
    mse=float(np.mean((p-y)**2))
    benchmark=float(np.mean((base-y)**2))
    return {"rows":len(y),"mse":mse,"constant_mse":benchmark,
            "mse_skill_vs_constant":1-mse/benchmark if benchmark>0 else None,
            "mae":float(np.mean(np.abs(p-y))),"mean_predicted_net":float(p.mean()),
            "mean_observed_net":float(y.mean())}

def evaluate(days,calendar,h,mode,model,offset,base,lo,hi,parent):
    rows=[]
    preds=[]
    actual=[]
    for i in schedule(days,lo,hi,h):
        require(lo<=i and i+h<hi,"PERIOD_BOUNDARY")
        a=days[i]
        y=a[:,15+(5,20).index(h)]
        p=predict(model,a[:,COLS],mode)+offset
        v=np.isfinite(y)
        preds.append(p[v])
        actual.append(net(y[v],SLIP))
        groups=select(p)
        rows.append({"signal_date":calendar[i],"exit_date":calendar[i+h],
                     "cohort_rows":len(y),"cohort_missing":int((~v).sum()),
                     "groups":{k:position_stats(y,idx,SLIP) if len(idx) else empty_stats()
                               for k,idx in groups.items()}})
    old=parent["window_records"]
    require(len(rows)==len(old)==parent["scheduled_windows"] and bool(rows),"WINDOW_SCOPE")
    for a,b in zip(rows,old,strict=True):
        require(all(a[k]==b[k] for k in ("signal_date","exit_date","cohort_rows","cohort_missing")),
                "V70_COHORT_PARITY")
        require(all(a["groups"][k]["selected"]==b["groups"][k]["selected"]
                    for k in ("top_5","top_10","top_20")),"V70_SELECTION_SIZE")
    summaries={k:summarize_group([r["groups"][k] for r in rows]) for k in rows[0]["groups"]}
    p,y=np.concatenate(preds),np.concatenate(actual)
    err=errors(p,y,base)
    require(err["rows"]==parent["probability_metrics"]["rows"],"V70_LABEL_COUNT")
    return {"scheduled_windows":len(rows),"return_prediction_errors":err,"groups":summaries,
            "v70_top_groups":{k:parent["groups"][k] for k in ("top_5","top_10","top_20")},
            "window_records":rows}

def run(root,supplement,key):
    parent,digest=read_local(root,PARENT)
    require(parent["status"]=="V70_NET_WIN_CLASSIFICATION_RESEARCH_COMPLETE"
            and parent["research_rows"]==TOTAL and parent["research_dates"]==810
            and parent["keyed_feature_sha256"]==FEATURE_SHA and parent["training_cutoff"]==CUTOFF
            and parent["target"]=="raw price proportional net return > 0 at 10 bps per side"
            and parent["approved_training_rows"]==parent["approved_total_return_rows"]==0
            and parent["model_release"]=="BLOCKED" and parent["trade_authorized"] is False,"V70_PARENT")
    prior={(r["year"],r["horizon"]):r for r in parent["results"]}
    require(len(parent["results"])==4 and set(prior)=={(y,h) for y in (2025,2026) for h in (5,20)},"V70_SCOPE")
    calendar=load_frozen_calendar(root,supplement)
    require(calendar[-1]=="2026-11-27","CALENDAR_END")
    panel=Panel(calendar)
    proof=join_run(root,calendar,key,on_lag1=panel.receive)
    days,meta=panel.finish(proof)
    require(meta["research_rows"]==TOTAL and meta["small_cohort_excluded_rows"]==0,"PANEL_SCOPE")
    cut=next(i for i,d in enumerate(calendar) if d>=CUTOFF)
    start=next(i for i,d in enumerate(calendar) if d.startswith("2025"))
    split=next(i for i,d in enumerate(calendar) if d.startswith("2026"))
    out=[]
    for h in (5,20):
        x,y,idx=samples(days,0,cut,h)
        models={m:fit(x,y,m) for m in MODES}
        n=len(y)
        tail={"minimum":float(y.min()),"maximum":float(y.max()),
              "abs_gt_50pct":int((np.abs(y)>.5).sum())}
        del x,y
        x,y,cidx=samples(days,cut,start,h)
        require((n,len(y))==EXPECTED[h] and max(idx)+h<cut<=min(cidx)
                and max(cidx)+h<start,"TRAINING_SCOPE")
        counts={"training_rows":n,"training_dates":len(idx),
                "last_training_exit":calendar[max(idx)+h],"calibration_rows":len(y),
                "calibration_dates":len(cidx),"first_calibration_signal":calendar[min(cidx)],
                "last_calibration_exit":calendar[max(cidx)+h]}
        for year in (2025,2026):
            require(all(prior[year,h][k]==v for k,v in counts.items()),"V70_TRAINING_PARITY")
            require(math.isclose(float((y>0).mean()),prior[year,h]["calibration_net_win_fraction"],
                                 rel_tol=1e-12,abs_tol=1e-12),"V70_CALIBRATION_PARITY")
        offsets={m:calibration(predict(models[m],x,m),y) for m in MODES}
        del x,y
        for m in MODES:
            offset,base=offsets[m]
            payload={"horizon":h,"mode":m,"cutoff":CUTOFF,"lambda":LAMBDA,
                     "parameters":[v.tolist() if isinstance(v,np.ndarray) else v for v in models[m]],
                     "offset":offset}
            sha=hashlib.sha256(json.dumps(payload,sort_keys=True,separators=(",",":"),allow_nan=False).encode()).hexdigest()
            for year,lo,hi in ((2025,start,split),(2026,split,len(calendar))):
                out.append({"year":year,"horizon":h,"model":m,**counts,"training_raw_net_tails":tail,
                            "coefficient_sha256":sha,"calibration_offset":offset,"calibration_mean_net":base,
                            **evaluate(days,calendar,h,m,models[m],offset,base,lo,hi,prior[year,h])})
    return {"status":"V71_COST_AWARE_PAYOFF_RESEARCH_COMPLETE",**meta,
            "v70_local_report_sha256":digest,"parent_report_not_independently_authenticated":True,
            "results":out,"target":"unclipped raw price proportional net return at 10 bps per side",
            "training_cutoff":CUTOFF,"fixed_l2":LAMBDA,"model_fit_runs":4,"calibration_fit_runs":4,
            "quadratic_terms_derived_from_same_15_factors":True,"no_winner_or_threshold_selected":True,
            "historical_years_previously_examined":True,"true_prospective_holdout":False,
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
