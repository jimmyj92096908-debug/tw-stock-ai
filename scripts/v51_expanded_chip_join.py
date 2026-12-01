"""Pinned expanded institutional join and prior-session availability sensitivity.

No model selection or fitting. Previous-session lag is a research assumption,
not evidence that the historical release/revision was actually available.
"""
import argparse
from collections import Counter,defaultdict
import hashlib
import json
from pathlib import Path
import numpy as np
from scripts.v51_institutional_gap_resume import prior,checked_folder,load_pairs,merge,read
from scripts.v51_institutional_gap_continue import first,validate_report,OUTPUT as SECOND
from scripts.v51_institutional_gap_isolate import OUTPUT,TARGETS,validate_isolated,DATES,DEFERRED
from scripts.v51_daily_chip_research import normalize
from scripts.v51_paired_ridge_research import Cohorts,PAIR_COUNTS,RAW_HASH,ADJ_HASH,TRANSITION_HASH,HORIZONS
from scripts.v51_reference_factor_research import run as reference_run
from scripts.v51_research_snapshot import verify,NAME,BASELINE
from scripts.v51_technical_research import SNAPSHOT_HASH
from scripts.v51_integrated_ridge_research import label
from scripts.v51_institutional_daily_windows import update_hash
from scripts.v51_issuer_depth import load_frozen_calendar,EXPECTED_HASH

PINS={
 "twse":(23,956286,754882,790,"7f669a2c27d6afcf19963f13823b2b229df084ebc9439310999e6f548a084840","62f937d28dd0a95e257ac9a5355974e5b6c186ea26a1a9634effcf7d394d3e57"),
 "tpex":(24,688650,467087,810,"903636791d1d131824ec26f9c984fcd01008a3d29dc7378311c2f2016bf71fac","7df6a4792432f9d8c99e38dc6f913091f34e2670b571789c801b7504fd13ca97")}
COUNTS=(996,1014,1012,1019,1008,1011,1000,1014,1023,1026,1021,1045,1021,1042,1067,1066,1080,1079,1074,1084)

def repairs(root):
    tp=prior(root)
    tw=first(root)
    _,_,r=read(checked_folder(root,SECOND)/"report.json",root)
    es=validate_report(r,DATES[3:])
    if len(es)!=1 or es[0].get("status")!="blocked" or es[0].get("reason_type")!="TimeoutError" or "response_sha256" in es[0]:
        raise ValueError("SECOND_REPORT_DRIFT")
    f=checked_folder(root,OUTPUT)
    _,_,r=read(f/"report.json",root)
    es=validate_isolated(r)
    if len(es)!=20 or any(e["status"]!="arithmetic_match" for e in es):
        raise ValueError("ISOLATED_BATCH_DRIFT")
    extra,counts=load_pairs(root,f,"twse",es,None)
    if set(extra)!=set(TARGETS) or tuple(counts[d] for d in TARGETS)!=COUNTS or set(extra)&set(tw):
        raise ValueError("ISOLATED_COUNTS_DRIFT")
    tw.update(extra)
    if set(tw)!=set(DATES)-{DEFERRED} or set(tp)!=set(DATES):
        raise ValueError("REPAIR_ROSTER")
    return {"twse":tw,"tpex":tp}

def verify_expanded(r):
    for m,p in PINS.items():
        a=r["markets"][m]
        if tuple(a[k] for k in ("verified_repair_dates","arithmetic_rows","strict20_window_rows","strict20_window_dates","arithmetic_rows_sha256","strict20_windows_sha256"))!=p:
            raise ValueError("EXPANDED_HASH_DRIFT")

class Join:
    def __init__(self,c,*,on_lag1=None):
        self.c=c
        self.chips={}
        self.windows=defaultdict(Counter)
        self.paired=Counter()
        self.joined=defaultdict(Counter)
        self.dates=defaultdict(set)
        self.years=defaultdict(Counter)
        self.sha={lag:hashlib.sha256() for lag in (0,1)}
        self.previous=None
        self.on_lag1=on_lag1
    def window(self,m,s,d,sums):
        a=self.windows[m]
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
        if k not in self.chips:
            self.chips[k]=np.full((len(self.c.calendar),3),np.nan)
        x=self.chips[k]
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
        if v is None:
            return
        z=np.asarray(adj[3],dtype=float)
        if z.shape!=(12,) or not np.isfinite(z).all():
            raise ValueError("TECHNICAL_VECTOR")
        for lag in (0,1):
            j=i-lag
            if j<0 or not np.isfinite(v[j]).all():
                continue
            a=self.joined[m,lag]
            a["joined_rows"]+=1
            self.dates[m,lag].add(d)
            self.years[m,lag,d[:4]]["joined_rows"]+=1
            x=np.concatenate((z,v[j]))
            update_hash(self.sha[lag],[m,s,d,self.c.calendar[j],x.tolist()])
            y=tuple(label(self.c.bars[m,s],i,h) for h in HORIZONS)
            if lag==1 and self.on_lag1 is not None:
                self.on_lag1(m,s,d,self.c.calendar[j],x.copy(),y)
            for h,value in zip(HORIZONS,y):
                if np.isfinite(value):
                    a["complete_raw_label_"+str(h)]+=1
                else:
                    a["missing_raw_label_"+str(h)]+=1
    def report(self):
        for m in PINS:
            a=self.windows[m]
            if a["window_rows"]!=a["outside_saved_price_roster"]+a["incomplete_20_price_volume"]+a["normalized_window_rows"]:
                raise ValueError("WINDOW_CONSERVATION")
            for lag in (0,1):
                b=self.joined[m,lag]
                if b["joined_rows"]>a["normalized_window_rows"] or any(b["joined_rows"]!=b["complete_raw_label_"+str(h)]+b["missing_raw_label_"+str(h)] for h in HORIZONS):
                    raise ValueError("JOIN_CONSERVATION")
        return {"window_counts":dict(self.windows),"scenarios":[
            {"lag_reference_sessions":lag,"markets":{m:{**self.joined[m,lag],"signal_dates":len(self.dates[m,lag]),
                  "normalized_windows_without_join":self.windows[m]["normalized_window_rows"]-self.joined[m,lag]["joined_rows"],
                  "by_year":{y:self.years[m,lag,y]["joined_rows"] for y in sorted({d[:4] for d in self.c.calendar})}} for m in PINS},
             "joined_rows":sum(self.joined[m,lag]["joined_rows"] for m in PINS),
             "common_market_dates":len(self.dates["twse",lag]&self.dates["tpex",lag]),
             "either_market_dates":len(self.dates["twse",lag]|self.dates["tpex",lag]),
             "keyed_feature_sha256":self.sha[lag].hexdigest()} for lag in (0,1)]}

def run(root,calendar,key,*,on_lag1=None,on_pair_audit=None,on_complete_audit=None):
    c=Cohorts(calendar)
    footer=verify(root/NAME,key,calendar,BASELINE,on_row=c.price)
    if footer["rows_sha256"]!=SNAPSHOT_HASH:
        raise ValueError("PINNED_PRICE")
    j=Join(c,on_lag1=on_lag1)
    extra=repairs(root)
    proof=merge(root,calendar,extra,on_window=j.window)
    verify_expanded(proof)
    for m,p in PINS.items():
        if j.windows[m]["window_rows"]!=p[2]:
            raise ValueError("WINDOW_CALLBACK_DRIFT")
    def pair(raw,adj):
        j.pair(raw,adj)
        if on_pair_audit is not None:
            on_pair_audit(raw,adj)
    proof=reference_run(root,calendar,key,on_pair=pair)
    if dict(j.paired)!=PAIR_COUNTS or proof["paired_raw_vector_sha256"]!=RAW_HASH or proof["reference_scenario_vector_sha256"]!=ADJ_HASH or proof["applied_reference_sha256"]!=TRANSITION_HASH:
        raise ValueError("PINNED_TECHNICAL")
    out=j.report()
    if on_complete_audit is not None:
        from scripts.v51_institutional_gap_priority import date_sets
        available=date_sets(root,calendar)
        on_complete_audit(j,{m:available|set(extra[m]) for m in PINS})
    return {"status":"EXPANDED_DAILY_CHIP_JOIN_COMPLETE","reference_sha256":EXPECTED_HASH,**out,
            "previous_daily_join_rows":552921,"previous_daily_join_dates":444,
            "lag1_requires_exact_prior_reference_session":True,"lag1_not_historical_publication_proof":True,
            "same_day_scenario_not_for_close_time_prediction":True,
            "stored_volume_unit_not_independently_verified":True,"historical_publication_time_verified":False,
            "tpex_positional_schema_research_only":True,"survivorship_bias_present":True,
            "raw_price_labels_only":True,"approved_training_rows":0,"model_fit_runs":0,
            "http_requests":0,"production_neon_writes":0,"line_messages_sent":0,"model_release":"BLOCKED"}

if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--root",type=Path,required=True)
    p.add_argument("--calendar-supplement",type=Path,required=True)
    p.add_argument("--vault",type=Path,required=True)
    a=p.parse_args()
    from scripts.twse_archive_key_vault import load_archive_key_hex
    key=load_archive_key_hex(a.vault)
    try:
        print(json.dumps(run(a.root,load_frozen_calendar(a.root,a.calendar_supplement),key),indent=2,allow_nan=False))
    finally:
        del key
