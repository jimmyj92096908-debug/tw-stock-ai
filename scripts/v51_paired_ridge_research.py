"""Retrospective paired Ridge diagnostic, raw-price labels only, no release."""
import argparse
from array import array
from collections import Counter
import json
import math
from pathlib import Path
import numpy as np
from scripts.v51_reference_factor_research import run as reference_run
from scripts.v51_research_snapshot import verify,NAME,BASELINE
from scripts.v51_technical_research import SNAPSHOT_HASH
from scripts.v51_raw_factor_snapshot import FIELDS
from scripts.v51_issuer_depth import load_frozen_calendar,EXPECTED_HASH

PAIR_COUNTS={"twse":807424,"tpex":472754}
RAW_HASH="e59fee779516ac5552a4ec0e750d4d6963e841428d6e094381d73f9d808b84de"
ADJ_HASH="a2674128d5f737858ee7f188e7253f380c7224ef2b47c8e9a2be5769f611cffb"
TRANSITION_HASH="4401a5de854efba634a8f212a265d52740c56ca45cbcba1230e91bac58a94084"
HORIZONS=(5,20)
WIDTH=26

class Cohorts:
    def __init__(self,calendar):
        self.calendar=calendar
        self.index={d:i for i,d in enumerate(calendar)}
        self.bars={}
        self.days={}
        self.counts=Counter()
        self.label_counts=Counter()
        self.previous=None
    def price(self,row):
        m,s,d,sig=row
        k=(m,s)
        if k not in self.bars:
            self.bars[k]=np.zeros((len(self.calendar),3),dtype=np.int64)
        v=self.bars[k][self.index[d]]
        if v[0]!=0:
            raise ValueError("PRICE_DUPLICATE")
        o,hi,lo,c,vol=map(int,sig.split(","))
        v[:]=(o,c,vol)
    def pair(self,raw,adj):
        m,s,d,x=raw
        k=(m,s,d)
        if raw[:3]!=adj[:3] or self.previous is not None and k<=self.previous:
            raise ValueError("PAIR_ORDER")
        self.previous=k
        z=adj[3]
        if len(x)!=12 or len(z)!=12 or not all(math.isfinite(v) for v in x+z):
            raise ValueError("PAIR_FEATURE")
        i=self.index[d]
        series=self.bars[m,s]
        labels=[]
        for h in HORIZONS:
            y=float("nan")
            if i+h<len(self.calendar):
                w=series[i+1:i+h+1]
                if np.all(w>0):
                    y=float(w[-1,1])/float(w[0,0])-1
            labels.append(y)
            self.label_counts[m,str(h)]+=int(math.isfinite(y))
        self.days.setdefault(i,array("d")).extend(x+z+labels)
        self.counts[m]+=1
    def matrix(self,i):
        return np.frombuffer(self.days[i],dtype=np.float64).reshape(-1,WIDTH)

def fit(cohorts,start,h,offset):
    """Pooled complete-case training, standardization strictly on mature train rows."""
    n=0
    dates=0
    sx=np.zeros(12)
    sxx=np.zeros((12,12))
    sxy=np.zeros(12)
    sy=0.
    label_col=24+HORIZONS.index(h)
    for i in sorted(cohorts.days):
        if i+h>=start:
            break
        a=cohorts.matrix(i)
        valid=np.isfinite(a[:,label_col])
        x=a[valid,offset:offset+12]
        y=np.clip(a[valid,label_col],-.5,.5)
        if not len(y):
            continue
        n+=len(y)
        dates+=1
        sx+=x.sum(axis=0)
        sxx+=x.T@x
        sxy+=x.T@y
        sy+=y.sum()
    if dates<60 or n<1000:
        raise ValueError("INSUFFICIENT_TRAIN")
    mean=sx/n
    centered=sxx-n*np.outer(mean,mean)
    std=np.sqrt(np.maximum(np.diag(centered)/n,0))
    std=np.where(std<1e-10,1.,std)
    gram=centered/np.outer(std,std)
    weights=np.linalg.solve(gram+2*np.eye(12),(sxy-sx*sy/n)/std)
    if not np.all(np.isfinite(weights)):
        raise ValueError("FIT_NONFINITE")
    return mean,std,weights,sy/n,n,dates

def ranks(x):
    _,inverse,counts=np.unique(x,return_inverse=True,return_counts=True)
    return (np.cumsum(counts)-(counts+1)/2)[inverse]

def ic(p,y):
    if len(y)<10:
        return None
    a,b=ranks(p),ranks(y)
    a=a-a.mean()
    b=b-b.mean()
    den=np.linalg.norm(a)*np.linalg.norm(b)
    return float(a@b/den) if den>0 else None

def evaluate(cohorts,start,end,h,offset,model):
    mean,std,weights,intercept,n,dates=model
    col=24+HORIZONS.index(h)
    stats=Counter()
    ics=[]
    complete_returns=[]
    excess=[]
    for i in range(start,end,h+1):
        # Schedule fixed by calendar, independent of labels or predictions.
        if i+h>=end:
            break
        stats["scheduled_windows"]+=1
        if i not in cohorts.days:
            stats["no_feature_cohort"]+=1
            continue
        a=cohorts.matrix(i)
        pred=(a[:,offset:offset+12]-mean)/std@weights+intercept
        if not np.all(np.isfinite(pred)):
            raise ValueError("PREDICTION_NONFINITE")
        y=a[:,col]
        valid=np.isfinite(y)
        stats["prediction_rows"]+=len(y)
        stats["mature_label_rows"]+=int(valid.sum())
        stats["missing_label_rows"]+=int((~valid).sum())
        selected=np.argsort(-pred,kind="stable")[:max(1,math.ceil(len(y)*.2))]
        stats["selected_rows"]+=len(selected)
        stats["selected_missing_label_rows"]+=int((~valid[selected]).sum())
        v=ic(pred[valid],y[valid])
        if v is not None:
            ics.append(v)
        if not valid.all():
            stats["incomplete_cohort_windows"]+=1
            continue
        stats["complete_cohort_windows"]+=1
        gross=float(y[selected].mean())
        complete_returns.append(gross)
        excess.append(gross-float(y.mean()))
    avg=lambda a:float(np.mean(a)) if a else None
    return {"training_rows":n,"training_signal_dates":dates,
            "last_permitted_training_signal":cohorts.calendar[start-h-1],
            "first_test_signal":cohorts.calendar[start],
            "test_period_last_reference_session":cohorts.calendar[end-1],
            "counts":dict(stats),"complete_case_rank_ic_windows":len(ics),
            "mean_complete_case_spearman_ic":avg(ics),
            "mean_top20pct_raw_gross_on_complete_cohorts":avg(complete_returns),
            "mean_top20pct_raw_excess_vs_equal_weight_on_complete_cohorts":avg(excess),
            "ridge_weights":[float(w) for w in weights]}

def experiment(cohorts):
    reports=[]
    for year in ("2025","2026"):
        start=next(i for i,d in enumerate(cohorts.calendar) if d.startswith(year))
        end=max(i for i,d in enumerate(cohorts.calendar) if d.startswith(year))+1
        for h in HORIZONS:
            result={}
            for label,offset in (("raw_same_segment",0),("reference_scenario",12)):
                result[label]=evaluate(cohorts,start,end,h,offset,fit(cohorts,start,h,offset))
            reports.append({"test_year":year,"horizon":h,"models":result})
    return reports

def load_cohort(root,calendar,key):
    cohort=Cohorts(calendar)
    footer=verify(root/NAME,key,calendar,BASELINE,on_row=cohort.price)
    if footer["rows_sha256"]!=SNAPSHOT_HASH:
        raise ValueError("PINNED_PRICE")
    proof=reference_run(root,calendar,key,on_pair=cohort.pair)
    if (dict(cohort.counts)!=PAIR_COUNTS or proof["paired_raw_vector_sha256"]!=RAW_HASH
        or proof["reference_scenario_vector_sha256"]!=ADJ_HASH
        or proof["applied_reference_sha256"]!=TRANSITION_HASH):
        raise ValueError("PINNED_PAIR")
    cohort.bars.clear()
    if dict(cohort.label_counts)!={('twse','5'):802282,('twse','20'):787020,
                                    ('tpex','5'):469257,('tpex','20'):458850}:
        raise ValueError('PINNED_LABEL_COUNTS')
    return cohort

def run(root,calendar,key):
    cohort=load_cohort(root,calendar,key)
    results=experiment(cohort)
    return {"status":"PAIRED_RIDGE_RETROSPECTIVE_RESEARCH_COMPLETE",
            "factor_fields":list(FIELDS),"pair_counts":dict(cohort.counts),
            "raw_label_counts":[{"market":m,"horizon":int(h),"rows":n}
                                for (m,h),n in sorted(cohort.label_counts.items())],
            "paired_raw_vector_sha256":RAW_HASH,"reference_scenario_vector_sha256":ADJ_HASH,
            "price_sha256":SNAPSHOT_HASH,"reference_sha256":EXPECTED_HASH,
            "results":results,"fixed_ridge_lambda":2,"training_label_clip":[-.5,.5],
            "test_labels_not_clipped":True,"expanding_train_mature_before_test":True,
            "prediction_cohort_not_filtered_by_future_labels":True,
            "complete_case_ic_subject_to_missing_label_bias":True,
            "gross_comparison_only_on_complete_cohort_windows":True,
            "no_hyperparameter_search":True,"no_transaction_costs":True,"raw_price_labels_only":True,
            "historical_point_in_time_verified":False,"survivorship_bias_present":True,
            "true_prospective_holdout":False,"corporate_action_coverage_verified":False,
            "approved_training_rows":0,"approved_total_return_rows":0,
            "production_neon_writes":0,"line_messages_sent":0,"http_requests":0,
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
