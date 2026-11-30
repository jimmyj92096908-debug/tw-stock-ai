"""Signed earnings yield ablation on the pinned missing-aware cohort."""
import argparse
from collections import Counter
import json
import math
from pathlib import Path
import numpy as np
from scripts.v51_missing_aware_research import load_joined,transform,fit
from scripts.v51_missing_nonlinear_research import PINNED,sensitivity
from scripts.v51_nonlinear_factor_research import predict
from scripts.v51_paired_ridge_research import HORIZONS,ic
from scripts.v51_adaptive_ridge_research import net
from scripts.v51_issuer_depth import load_frozen_calendar

BASE_HASH="2a1dc2a2db789bff9bd6cfed90da50da60c544bd2c6f07d5d8c4494cc7e9e761"
EPS=16
PE=18
SCALE=10000
NAMES=("original_pe27","signed_ep27","no_valuation25")

def substitute(a,closes):
    if a.ndim!=2 or a.shape[1]!=23 or closes.shape!=(len(a),) or closes.dtype.kind not in "iu":
        raise ValueError("INPUT")
    x=a[:,:21].copy()
    counts=Counter()
    for j in range(len(x)):
        eps,pe=x[j,EPS],x[j,PE]
        close=int(closes[j])
        x[j,PE]=np.nan
        if not math.isfinite(eps):
            counts["eps_missing"]+=1
        elif close<=0:
            counts["authenticated_close_missing"]+=1
        elif eps>0 and not math.isfinite(pe):
            # Preserve original positive-EPS price-conflict quarantine.
            counts["positive_eps_original_pe_missing"]+=1
        elif eps<=0 and math.isfinite(pe):
            counts["nonpositive_eps_unexpected_pe"]+=1
        else:
            price=close/SCALE
            if eps>0:
                implied=price/eps
                if pe<=0 or not math.isclose(implied,pe,rel_tol=.01,abs_tol=.01):
                    counts["original_pe_disagrees_with_authenticated_close"]+=1
                    continue
            value=eps/price
            if not math.isfinite(value):
                raise ValueError("NONFINITE_EP")
            x[j,PE]=value
            counts["ep_numeric"]+=1
            if eps<=0:
                counts["nonpositive_eps_recovered"]+=1
                counts["negative_eps" if eps<0 else "zero_eps"]+=1
    return np.column_stack((transform(x),a[:,21:])),counts

def compare(original,alternate,calendar,start,end,h):
    cols=list(range(27))
    reduced=[j for j in cols if j not in (18,24)]
    cases=((original,cols),(alternate,cols),(original,reduced))
    fits=[fit(d,start,h,c) for d,c in cases]
    if any(m is None for m in fits):
        raise ValueError("INSUFFICIENT_TRAINING")
    if len({m[-2:] for m in fits})!=1:
        raise ValueError("TRAIN_COHORT")
    col=27+HORIZONS.index(h)
    schedule=[]
    for i in sorted(original):
        if start<=i and i+h<end and (not schedule or i>schedule[-1]+h):
            schedule.append(i)
    windows=[]
    for i in schedule:
        y=original[i][:,col]
        valid=np.isfinite(y)
        w={"signal":calendar[i],"exit":calendar[i+h],"missing_labels":int((~valid).sum()),"models":{}}
        for k,(days,c),m in zip(NAMES,cases,fits):
            a=days[i]
            if not np.array_equal(a[:,col],y,equal_nan=True):
                raise ValueError("LABEL_DRIFT")
            p=predict(a[:,c],m)
            selected=np.argsort(-p,kind="stable")[:max(1,math.ceil(len(p)*.2))]
            d={"rank_ic":ic(p[valid],y[valid]),"selected_missing_labels":int((~valid[selected]).sum())}
            if valid.all():
                g=float(y[selected].mean())
                d.update(net_scenario=net(g,10),raw_excess=g-float(y.mean()))
            w["models"][k]=d
        windows.append(w)
    avg=lambda v:float(np.mean(v)) if v else None
    out={}
    for k in NAMES:
        r=[w["models"][k] for w in windows]
        scores=[v["rank_ic"] for v in r if v["rank_ic"] is not None]
        returns=[v["net_scenario"] for v in r if "net_scenario" in v]
        out[k]={"mean_rank_ic":avg(scores),"ic_windows":len(scores),
                "complete_windows":len(returns),"mean_net_scenario":avg(returns),
                "worst_net_scenario":min(returns,default=None),
                "mean_raw_excess":avg([v["raw_excess"] for v in r if "raw_excess" in v])}
    pairs=[]
    for k in NAMES[1:]:
        rows=[(w["models"][k],w["models"][NAMES[0]]) for w in windows]
        pairs.append({"candidate":k,"reference":NAMES[0],
                      "ic_delta":sensitivity([a["rank_ic"]-b["rank_ic"] for a,b in rows if a["rank_ic"] is not None and b["rank_ic"] is not None]),
                      "net_delta":sensitivity([a["net_scenario"]-b["net_scenario"] for a,b in rows if "net_scenario" in a and "net_scenario" in b])})
    return {"scheduled_windows":len(schedule),"training_rows":fits[0][-2],"training_dates":fits[0][-1],
            "models":out,"paired_sensitivity":pairs,"windows":windows}

def run(root,calendar,key):
    alt={}
    counts=Counter()
    by_year={}
    def receive(i,a,closes):
        alt[i],c=substitute(a,closes)
        counts.update(c)
        by_year.setdefault(calendar[i][:4],Counter()).update(c)
    original,meta=load_joined(root,calendar,key,on_joined_day=receive)
    if (meta["feature_sha256"]!=BASE_HASH or meta["experiment_rows"]!=61989
        or meta["experiment_dates"]!=48 or set(original)!=set(alt)):
        raise ValueError("PINNED_COHORT")
    if sum(counts[k] for k in ("eps_missing","authenticated_close_missing","positive_eps_original_pe_missing",
        "nonpositive_eps_unexpected_pe","original_pe_disagrees_with_authenticated_close","ep_numeric"))!=61989:
        raise ValueError("EP_CONSERVATION")
    results=[]
    for year in ("2025","2026"):
        start=next(i for i,d in enumerate(calendar) if d.startswith(year))
        end=max(i for i,d in enumerate(calendar) if d.startswith(year))+1
        for h in HORIZONS:
            r=compare(original,alt,calendar,start,end,h)
            nw,n,nd,_,i27,complete=PINNED[year,h]
            b=r["models"]["original_pe27"]
            if ((r["scheduled_windows"],r["training_rows"],r["training_dates"])!=(nw,n,nd)
                or b["mean_rank_ic"] is None or abs(b["mean_rank_ic"]-i27)>1e-8
                or any(v["complete_windows"]!=complete for v in r["models"].values())):
                raise ValueError("BASELINE_DRIFT")
            results.append({"year":year,"horizon":h,**r})
    return {**meta,"status":"EARNINGS_YIELD_EXPLORATORY_REPLAY_COMPLETE",
            "ep_counts":dict(counts),"ep_by_year":by_year,"results":results,
            "earnings_yield_fraction_not_dividend_yield":True,"eps_is_unverified_arithmetic_proxy":True,
            "positive_pe_consistency_relative_tolerance":.01,"positive_pe_consistency_absolute_tolerance":.01,
            "original_positive_eps_price_conflict_not_overridden":True,
            "raw_same_signal_close_used":True,"original_model_reproduced":True,
            "historical_point_in_time_verified":False,"approved_training_rows":0,"model_release":"BLOCKED"}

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
