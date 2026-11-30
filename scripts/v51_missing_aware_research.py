"""Offline missingness audit and broader-cohort Ridge comparison, research only."""
import argparse
from collections import Counter,defaultdict
import hashlib
import json
import math
from pathlib import Path
import numpy as np
from scripts.v51_integrated_ridge_research import load_panel,label,cross_rank,FUND,CHIP,PANEL_HASH
from scripts.v51_paired_ridge_research import Cohorts,PAIR_COUNTS,RAW_HASH,ADJ_HASH,TRANSITION_HASH,HORIZONS,ic,ranks
from scripts.v51_reference_factor_research import run as reference_run
from scripts.v51_research_snapshot import verify,NAME,BASELINE,enc
from scripts.v51_technical_research import SNAPSHOT_HASH
from scripts.v51_adaptive_ridge_research import net
from scripts.v51_issuer_depth import load_frozen_calendar,EXPECTED_HASH

MODELS={"technical12":list(range(12)),"technical_chip15":list(range(15)),
        "observed_fundamental_rank21":list(range(21)),"missing_aware27":list(range(27))}

class Inventory:
    def __init__(self,calendar):
        self.index={d:i for i,d in enumerate(calendar)}
        self.rows={}
        self.counts=Counter()
        self.patterns=Counter()
        self.reasons=defaultdict(Counter)
        self.by_year=defaultdict(Counter)
    def consume(self,k,row,x):
        m,s,d=k
        missing=~np.isfinite(x[3:])
        self.patterns["".join("1" if v else "0" for v in missing)]+=1
        q=row["fundamental_quality_status"]
        if not isinstance(q,dict) or set(q)!=set(FUND):
            raise ValueError("QUALITY_SCHEMA")
        for j,f in enumerate(FUND):
            if missing[j]:
                reason=q[f]
                if not isinstance(reason,str) or not reason or len(reason)>128:
                    raise ValueError("QUALITY_STATUS")
                self.reasons[f][reason]+=1
        yr=self.by_year[d[:4]]
        yr["panel_rows"]+=1
        if s in ("1589","1808") or d not in self.index:
            self.counts["out_of_scope"]+=1
            return
        dates=row["institutional_source_dates"]
        if not np.isfinite(x[:3]).all():
            self.counts["missing_chip"]+=1
            return
        if (not isinstance(dates,list) or len(dates)!=20 or len(set(dates))!=20
            or not all(isinstance(t,str) and t in self.index and t<=d for t in dates)):
            self.counts["unverified_chip_dates"]+=1
            return
        if k in self.rows:
            raise ValueError("DUPLICATE")
        self.rows[k]=x
        self.counts["eligible_chip_rows"]+=1
        yr["eligible_chip_rows"]+=1
        if missing.any():
            self.counts["eligible_with_missing_fundamental"]+=1
            yr["eligible_with_missing_fundamental"]+=1
        else:
            self.counts["eligible_complete"]+=1
            yr["eligible_complete"]+=1

def inventory(root,calendar):
    inv=Inventory(calendar)
    panel=load_panel(root,calendar,on_numeric=inv.consume)
    if (len(panel.seen)!=63291 or panel.counts["complete_extra_factors"]!=38425
        or inv.counts["eligible_complete"]!=38425
        or len(inv.rows)!=inv.counts["eligible_chip_rows"]
        or sum(inv.patterns.values())!=len(panel.seen)):
        raise ValueError("PINNED_INVENTORY")
    meta={"panel_sha256":PANEL_HASH,"panel_rows":len(panel.seen),
          "factor_missing_reason_counts":dict(inv.reasons),
          "fundamental_missing_pattern_counts":dict(inv.patterns),
          "pattern_field_order":list(FUND),"pattern_one_means_missing":True,
          "inventory_counts":dict(inv.counts),"by_year":dict(inv.by_year),
          "historical_point_in_time_verified":False,"approved_training_rows":0,
          "approved_total_return_rows":0,"model_release":"BLOCKED",
          "production_neon_writes":0,"line_messages_sent":0,"http_requests":0}
    return inv,meta

def transform(x):
    if x.ndim!=2 or x.shape[1]!=21 or not len(x) or not np.isfinite(x[:,:15]).all() or np.isinf(x).any():
        raise ValueError("TRANSFORM_INPUT")
    z=np.zeros_like(x)
    z[:,:15]=cross_rank(x[:,:15])
    missing=~np.isfinite(x[:,15:])
    for j in range(6):
        valid=~missing[:,j]
        n=int(valid.sum())
        if n:
            z[valid,15+j]=(2*ranks(x[valid,15+j])+1-n)/n
    # Zero here is neutral rank, never a fabricated financial value.
    return np.column_stack((z,missing.astype(float)))

def fit(days,start,h,cols):
    col=27+HORIZONS.index(h)
    blocks=[a[np.isfinite(a[:,col])] for i,a in sorted(days.items()) if i+h<start]
    blocks=[a for a in blocks if len(a)]
    n=sum(len(a) for a in blocks)
    if len(blocks)<8 or n<1000:
        return None
    x=np.concatenate([a[:,cols] for a in blocks])
    y=np.clip(np.concatenate([a[:,col] for a in blocks]),-.5,.5)
    mean=x.mean(axis=0)
    std=x.std(axis=0)
    std=np.where(std<1e-10,1.,std)
    z=(x-mean)/std
    w=np.linalg.solve(z.T@z+2*np.eye(len(cols)),z.T@(y-y.mean()))
    if not np.isfinite(w).all():
        raise ValueError("FIT")
    return mean,std,w,float(y.mean()),n,len(blocks)

def evaluate(days,calendar,start,end,h):
    models={k:fit(days,start,h,c) for k,c in MODELS.items()}
    if any(v is None for v in models.values()):
        return {"status":"INSUFFICIENT_TRAINING"}
    scheduled=[]
    for i in sorted(days):
        if start<=i and i+h<end and (not scheduled or i>scheduled[-1]+h):
            scheduled.append(i)
    col=27+HORIZONS.index(h)
    out={}
    avg=lambda a:float(np.mean(a)) if len(a) else None
    for k,cols in MODELS.items():
        mean,std,w,b,n,nd=models[k]
        counts=Counter()
        scores=[]
        gross=[]
        excess=[]
        for i in scheduled:
            a=days[i]
            y=a[:,col]
            valid=np.isfinite(y)
            pred=(a[:,cols]-mean)/std@w+b
            if not np.isfinite(pred).all():
                raise ValueError("PREDICTION")
            selected=np.argsort(-pred,kind="stable")[:max(1,math.ceil(len(y)*.2))]
            counts["prediction_rows"]+=len(y)
            counts["missing_labels"]+=int((~valid).sum())
            counts["selected_rows"]+=len(selected)
            counts["selected_missing_labels"]+=int((~valid[selected]).sum())
            counts["selected_with_missing_fundamental"]+=int(np.any(a[selected,21:27]>0,axis=1).sum())
            v=ic(pred[valid],y[valid])
            if v is not None:
                scores.append(v)
            if valid.all():
                counts["complete_windows"]+=1
                g=float(y[selected].mean())
                gross.append(g)
                excess.append(g-float(y.mean()))
            else:
                counts["incomplete_windows"]+=1
        out[k]={"training_rows":n,"training_dates":nd,"counts":dict(counts),
                "ic_windows":len(scores),"mean_rank_ic":avg(scores),
                "mean_raw_excess_complete_windows":avg(excess),
                "mean_net_10bps_each_way_complete_windows":avg([net(g,10) for g in gross])}
    return {"status":"MISSING_AWARE_FIT_COMPLETE","scheduled_windows":len(scheduled),
            "signal_dates":[calendar[i] for i in scheduled],"models":out}

def load_joined(root,calendar,key,*,on_joined_day=None,on_keyed_day=None):
    inv,meta=inventory(root,calendar)
    c=Cohorts(calendar)
    footer=verify(root/NAME,key,calendar,BASELINE,on_row=c.price)
    if footer["rows_sha256"]!=SNAPSHOT_HASH:
        raise ValueError("PINNED_PRICE")
    paired=Counter()
    joined=Counter()
    complete=Counter()
    groups=defaultdict(list)
    def receive(raw,adj):
        m,s,d=raw[:3]
        k=(m,s,d)
        paired[m]+=1
        if k not in inv.rows:
            return
        x=inv.rows.pop(k)
        joined[m]+=1
        complete[m]+=int(np.isfinite(x).all())
        i=inv.index[d]
        groups[i].append((k,np.concatenate((adj[3],x,[label(c.bars[m,s],i,h) for h in HORIZONS]))))
    proof=reference_run(root,calendar,key,on_pair=receive)
    if (dict(paired)!=PAIR_COUNTS or proof["paired_raw_vector_sha256"]!=RAW_HASH
        or proof["reference_scenario_vector_sha256"]!=ADJ_HASH or proof["applied_reference_sha256"]!=TRANSITION_HASH
        or dict(complete)!={"twse":24162,"tpex":13570}
        or sum(joined.values())+len(inv.rows)!=inv.counts["eligible_chip_rows"]):
        raise ValueError("PINNED_JOIN")
    days={}
    small=0
    sha=hashlib.sha256()
    for i,rows in sorted(groups.items()):
        if len(rows)<10:
            small+=len(rows)
            continue
        rows=sorted(rows,key=lambda r:r[0])
        a=np.stack([v for _,v in rows])
        z=transform(a[:,:21])
        days[i]=np.column_stack((z,a[:,21:]))
        if on_joined_day is not None:
            closes=np.array([c.bars[k[0],k[1]][i,1] for k,_ in rows],dtype=np.int64)
            on_joined_day(i,a.copy(),closes)
        if on_keyed_day is not None:
            on_keyed_day(i,tuple(k for k,_ in rows),a.copy())
        for (k,_),v in zip(rows,z):
            sha.update(enc([list(k),v.tolist()])+b"\n")
    c.bars.clear()
    return days,{**meta,"joined_counts":dict(joined),
            "complete_join_reproduced":dict(complete),"unmatched_rows":len(inv.rows),
            "small_cohort_rows_excluded":small,"experiment_rows":sum(len(a) for a in days.values()),
            "experiment_dates":len(days),"feature_sha256":sha.hexdigest(),"reference_sha256":EXPECTED_HASH,
            "neutral_missing_rank_not_raw_zero":True,"missing_indicators":6,
            "same_broader_cohort_for_all_models":True,"not_directly_comparable_to_complete_case_cohort":True,
            "training_labels_exit_strictly_before_test":True,"raw_price_labels_only":True,
            "test_years_previously_examined":True,"survivorship_bias_present":True,
            "true_prospective_holdout":False,"no_policy_selected_for_release":True,
            "complete_window_returns_subject_to_selection_bias":True,
            "cost_scenario_not_actual_execution":True,"original_panel_not_modified":True}

def run(root,calendar,key):
    days,meta=load_joined(root,calendar,key)
    results=[]
    for year in ("2025","2026"):
        start=next(i for i,d in enumerate(calendar) if d.startswith(year))
        end=max(i for i,d in enumerate(calendar) if d.startswith(year))+1
        for h in HORIZONS:
            results.append({"year":year,"horizon":h,**evaluate(days,calendar,start,end,h)})
    return {**meta,"status":"MISSING_AWARE_EXPLORATORY_REPLAY_COMPLETE","results":results}

if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--root",type=Path,required=True)
    p.add_argument("--calendar-supplement",type=Path,required=True)
    p.add_argument("--vault",type=Path)
    p.add_argument("--audit-only",action="store_true")
    a=p.parse_args()
    calendar=load_frozen_calendar(a.root,a.calendar_supplement)
    if a.audit_only:
        _,meta=inventory(a.root,calendar)
        result={**meta,"status":"FUNDAMENTAL_MISSINGNESS_AUDIT_COMPLETE","model_fit_runs":0}
    else:
        if a.vault is None:
            p.error("--vault is required unless --audit-only")
        from scripts.twse_archive_key_vault import load_archive_key_hex
        key=load_archive_key_hex(a.vault)
        try:
            result=run(a.root,calendar,key)
        finally:
            del key
    print(json.dumps(result,indent=2,allow_nan=False))
