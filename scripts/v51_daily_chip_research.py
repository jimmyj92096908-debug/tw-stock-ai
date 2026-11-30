"""Daily technical/chip paired research, raw-price outcomes; no live approval."""
import argparse
from array import array
from collections import Counter,defaultdict
import hashlib
import json
import math
from pathlib import Path
import numpy as np
from scripts.v51_institutional_daily_windows import run as window_run,update_hash
from scripts.v51_paired_ridge_research import Cohorts,PAIR_COUNTS,RAW_HASH,ADJ_HASH,TRANSITION_HASH,HORIZONS,ic
from scripts.v51_reference_factor_research import run as reference_run
from scripts.v51_research_snapshot import verify,NAME,BASELINE
from scripts.v51_technical_research import SNAPSHOT_HASH
from scripts.v51_integrated_ridge_research import cross_rank,label
from scripts.v51_adaptive_ridge_research import net
from scripts.v51_missing_nonlinear_research import sensitivity
from scripts.v51_issuer_depth import load_frozen_calendar,EXPECTED_HASH

PINS={
 "twse":(932662,419483,"9e39fafb402fa8b7f3d775864fc4d63229ee0ecc0b86dc70b5bccf3ed6b48901","9046ab95a64f9717e2a4e869d4248dbfb9a2696c926ba89a66417c6097826175"),
 "tpex":(670618,249528,"6a578bf25a8a57029c34c6951fefd1d50ddf14299b2d448bae0bc3ab64702c75","fc0a8ba483e65a8f16f4279f278af27ff99eb9f99125618d7605e4b087c44c23")
}
MODELS={"technical12":list(range(12)),"technical_chip15":list(range(15))}
WIDTH=17

def normalize(series,i,sums):
    if i<19 or i>=len(series):
        return None
    block=series[i-19:i+1]
    if block.shape!=(20,3) or not np.all(block>0):
        return None
    volume=sum(map(int,block[:,2]))
    return tuple(float(n)/volume for n in sums)

class Join:
    def __init__(self,cohort):
        self.c=cohort
        self.chips={}
        self.counts=defaultdict(Counter)
        self.groups={}
        self.paired=Counter()
        self.by_year=defaultdict(Counter)
        self.previous=None
        self.sha=hashlib.sha256()
        self.label_counts=Counter()
    def window(self,m,s,d,sums):
        a=self.counts[m]
        a["window_rows"]+=1
        k=m,s
        if k not in self.c.bars or s in ("1589","1808"):
            a["outside_saved_price_roster"]+=1
            return
        i=self.c.index[d]
        v=normalize(self.c.bars[k],i,sums)
        if v is None:
            a["incomplete_20_price_volume"]+=1
            return
        x=self.chips.setdefault(k,np.full((len(self.c.calendar),3),np.nan)) if k not in self.chips else self.chips[k]
        if np.isfinite(x[i]).any():
            raise ValueError("DUPLICATE_WINDOW")
        x[i]=v
        a["normalized_window_rows"]+=1
    def pair(self,raw,adj):
        m,s,d=raw[:3]
        k=m,s,d
        if raw[:3]!=adj[:3] or self.previous is not None and k<=self.previous:
            raise ValueError("PAIR_ORDER")
        self.previous=k
        self.paired[m]+=1
        i=self.c.index[d]
        v=self.chips.get((m,s))
        if v is None or not np.isfinite(v[i]).all():
            return
        z=np.asarray(adj[3],dtype=float)
        if z.shape!=(12,) or not np.isfinite(z).all():
            raise ValueError("TECHNICAL_VECTOR")
        y=[label(self.c.bars[m,s],i,h) for h in HORIZONS]
        x=np.concatenate((z,v[i]))
        self.groups.setdefault(i,array("d")).extend([*x,*y])
        self.counts[m]["joined_rows"]+=1
        self.by_year[m,d[:4]]["joined_rows"]+=1
        for h,value in zip(HORIZONS,y):
            self.label_counts[m,str(h)]+=int(math.isfinite(value))
        update_hash(self.sha,[m,s,d,x.tolist()])
        v[i]=np.nan
    def finish(self):
        for m,a in self.counts.items():
            remaining=sum(int(np.isfinite(v[:,0]).sum()) for (market,_),v in self.chips.items() if market==m)
            a["normalized_without_technical_pair"]=remaining
            if a["window_rows"]!=a["outside_saved_price_roster"]+a["incomplete_20_price_volume"]+a["normalized_window_rows"] or a["normalized_window_rows"]!=a["joined_rows"]+remaining:
                raise ValueError("JOIN_CONSERVATION")
        self.chips.clear()
        days={}
        small=0
        for i,v in sorted(self.groups.items()):
            a=np.frombuffer(v,dtype=np.float64).reshape(-1,WIDTH)
            if len(a)<10:
                small+=len(a)
                continue
            a[:,:15]=cross_rank(a[:,:15])
            days[i]=a
        if sum(map(len,days.values()))+small!=sum(a["joined_rows"] for a in self.counts.values()):
            raise ValueError("COHORT_CONSERVATION")
        return days,{"join_counts":dict(self.counts),"joined_feature_sha256":self.sha.hexdigest(),
            "joined_label_counts":{m:{str(h):self.label_counts[m,str(h)] for h in HORIZONS} for m in PINS},
            "experiment_rows":sum(map(len,days.values())),"experiment_dates":len(days),
            "small_cohort_excluded_rows":small,
            "by_year":{y:{"experiment_dates":sum(self.c.calendar[i].startswith(y) for i in days),
                           "experiment_rows":sum(len(a) for i,a in days.items() if self.c.calendar[i].startswith(y)),
                           "joined_rows_by_market":{m:self.by_year[m,y]["joined_rows"] for m in PINS}}
                       for y in sorted({d[:4] for d in self.c.calendar})}}

def fit(days,start,h,cols):
    col=15+HORIZONS.index(h)
    blocks=[a[np.isfinite(a[:,col])] for i,a in sorted(days.items()) if i+h<start]
    blocks=[a for a in blocks if len(a)]
    n=sum(map(len,blocks))
    if n<1000 or len(blocks)<60:
        raise ValueError("INSUFFICIENT_TRAINING")
    x=np.concatenate([a[:,cols] for a in blocks])
    y=np.clip(np.concatenate([a[:,col] for a in blocks]),-.5,.5)
    mu=x.mean(axis=0)
    std=x.std(axis=0)
    std=np.where(std<1e-10,1.,std)
    z=(x-mu)/std
    w=np.linalg.solve(z.T@z+2*np.eye(len(cols)),z.T@(y-y.mean()))
    if not np.isfinite(w).all():
        raise ValueError("FIT_NONFINITE")
    return mu,std,w,float(y.mean()),n,len(blocks)

def compare(days,calendar,start,end,h):
    models={k:fit(days,start,h,c) for k,c in MODELS.items()}
    if len({v[-2:] for v in models.values()})!=1:
        raise ValueError("TRAINING_COHORT")
    schedule=[]
    for i in sorted(days):
        if start<=i and i+h<end and (not schedule or i>schedule[-1]+h):
            schedule.append(i)
    col=15+HORIZONS.index(h)
    records={k:[] for k in models}
    for i in schedule:
        a=days[i]
        y=a[:,col]
        valid=np.isfinite(y)
        for k,c in MODELS.items():
            mu,std,w,b,_,_=models[k]
            p=(a[:,c]-mu)/std@w+b
            if not np.isfinite(p).all():
                raise ValueError("PREDICTION")
            selected=np.argsort(-p,kind="stable")[:max(1,math.ceil(len(y)*.2))]
            r={"signal_date":calendar[i],"rows":len(y),"missing_labels":int((~valid).sum()),
               "selected_missing_labels":int((~valid[selected]).sum()),"ic":ic(p[valid],y[valid]),
               "net":None,"excess":None}
            if valid.all():
                g=float(y[selected].mean())
                r.update(net=net(g,10),excess=g-float(y.mean()))
            records[k].append(r)
    avg=lambda v:float(np.mean(v)) if v else None
    result={}
    for k,rows in records.items():
        values=[r["net"] for r in rows if r["net"] is not None]
        scores=[r["ic"] for r in rows if r["ic"] is not None]
        result[k]={"mean_rank_ic":avg(scores),"ic_windows":len(scores),
                   "complete_windows":len(values),"mean_net_scenario":avg(values),
                   "worst_net_scenario":min(values,default=None),
                   "mean_raw_excess":avg([r["excess"] for r in rows if r["excess"] is not None]),
                   "prediction_rows":sum(r["rows"] for r in rows),
                   "missing_labels":sum(r["missing_labels"] for r in rows),
                   "selected_missing_labels":sum(r["selected_missing_labels"] for r in rows)}
    pairs=list(zip(records["technical_chip15"],records["technical12"]))
    n,nd=models["technical12"][-2:]
    return {"scheduled_windows":len(schedule),"training_rows":n,"training_dates":nd,
            "models":result,"paired_ic_delta":sensitivity([a["ic"]-b["ic"] for a,b in pairs if a["ic"] is not None and b["ic"] is not None]),
            "paired_net_delta":sensitivity([a["net"]-b["net"] for a,b in pairs if a["net"] is not None and b["net"] is not None])}

def run(root,calendar,key):
    c=Cohorts(calendar)
    footer=verify(root/NAME,key,calendar,BASELINE,on_row=c.price)
    if footer["rows_sha256"]!=SNAPSHOT_HASH:
        raise ValueError("PINNED_PRICE")
    j=Join(c)
    proof=window_run(root,calendar,on_window=j.window)
    for m,p in PINS.items():
        a=proof["markets"][m]
        if (a["counts"]["ARITHMETIC_MATCH"],a["counts"]["strict20_window_rows"],a["arithmetic_rows_sha256"],a["strict20_windows_sha256"])!=p or j.counts[m]["window_rows"]!=p[1]:
            raise ValueError("PINNED_WINDOWS")
    if proof["common_strict20_window_dates"]!=444:
        raise ValueError("WINDOW_DATE_DRIFT")
    proof2=reference_run(root,calendar,key,on_pair=j.pair)
    if dict(j.paired)!=PAIR_COUNTS or proof2["paired_raw_vector_sha256"]!=RAW_HASH or proof2["reference_scenario_vector_sha256"]!=ADJ_HASH or proof2["applied_reference_sha256"]!=TRANSITION_HASH:
        raise ValueError("PINNED_TECHNICAL")
    days,meta=j.finish()
    c.bars.clear()
    results=[]
    for year in ("2025","2026"):
        start=next(i for i,d in enumerate(calendar) if d.startswith(year))
        end=max(i for i,d in enumerate(calendar) if d.startswith(year))+1
        for h in HORIZONS:
            results.append({"year":year,"horizon":h,**compare(days,calendar,start,end,h)})
    return {"status":"DAILY_TECHNICAL_CHIP_EXPLORATORY_REPLAY_COMPLETE","reference_sha256":EXPECTED_HASH,
            **meta,"results":results,"same_cohort_for_both_models":True,
            "chip_features":["foreign_net20_over_stored_volume20","trust_net20_over_stored_volume20","dealer_net20_over_stored_volume20"],
            "not_same_chip_definition_as_monthly_panel":True,"stored_volume_unit_not_independently_verified":True,
            "strict20_price_volume_and_institutional_reference_sessions":True,
            "tpex_positional_schema_research_only":True,"historical_publication_time_verified":False,
            "raw_price_labels_only":True,"cost_scenario_not_actual_execution":True,
            "test_years_previously_examined":True,"survivorship_bias_present":True,
            "complete_window_returns_subject_to_selection_bias":True,
            "true_prospective_holdout":False,"approved_training_rows":0,"approved_total_return_rows":0,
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
