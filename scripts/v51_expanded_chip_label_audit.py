"""Audit exact lag1 cohort outcome paths against frozen action evidence.

Cash accrual is a diagnostic scenario, never an approved total-return label.
Future action information is confined to outcome diagnostics, not features.
"""
import argparse
from bisect import bisect_left,bisect_right
from collections import Counter,defaultdict
from fractions import Fraction
import hashlib
import json
from pathlib import Path
import numpy as np
from scripts.v51_expanded_cash_evidence import frozen_events,collect_expanded,FINAL_HASH
from scripts.v51_cash_action_evidence import reconcile
from scripts.v51_cash_return_scenario import CASH_TYPE
from scripts.v51_expanded_chip_join import run as join_run
from scripts.v51_expanded_chip_fixed_research import COUNTS,TOTAL,FEATURE_SHA
from scripts.v51_paired_ridge_research import Cohorts,HORIZONS
from scripts.v51_integrated_ridge_research import label
from scripts.v51_research_snapshot import verify,NAME,BASELINE,enc
from scripts.v51_technical_research import SNAPSHOT_HASH
from scripts.v51_institutional_daily_windows import update_hash
from scripts.v51_issuer_depth import load_frozen_calendar,EXPECTED_HASH

WITNESS_SHA="92147aa60bdba6112e2f0e7214a48d6f7580177e4a79222eeb36d5db3fa1294e"
BUCKETS=("right_censored","missing_price_or_volume_path","no_observed_event",
         "entry_day_event_excluded","unresolved_holding_event","strict_cash_scenario")

class Audit:
    def __init__(self,c,events,witnesses):
        self.c=c
        if len(events)!=len(set(events)):
            raise ValueError("DUPLICATE_EVENT")
        grouped=defaultdict(list)
        for m,s,d,t in events:
            grouped[m,s].append((d,t))
        self.events={k:sorted(v) for k,v in grouped.items()}
        self.dates={k:[d for d,t in v] for k,v in self.events.items()}
        self.cash={}
        event_set=set(events)
        for m,s,d,v,prev,ref in witnesses:
            k=m,s,d,CASH_TYPE
            amount=Fraction(v)
            if k not in event_set or k in self.cash or amount<=0 or Fraction(prev)-Fraction(ref)!=amount:
                raise ValueError("CASH_WITNESS")
            self.cash[k]=amount
        self.count=Counter()
        self.buckets=defaultdict(Counter)
        self.years=defaultdict(Counter)
        self.delta=Counter()
        self.used={h:set() for h in HORIZONS}
        self.sha=hashlib.sha256()
        self.scenario_sha={h:hashlib.sha256() for h in HORIZONS}
        self.previous=None
    def receive(self,m,s,d,source,x,y):
        k=m,s,d
        i=self.c.index[d]
        if m not in COUNTS or s in ("1589","1808") or i<1 or source!=self.c.calendar[i-1] or self.previous is not None and k<=self.previous:
            raise ValueError("LAG_IDENTITY")
        self.previous=k
        x=np.asarray(x,dtype=float)
        if x.shape!=(15,) or not np.isfinite(x).all() or len(y)!=len(HORIZONS):
            raise ValueError("FEATURE")
        update_hash(self.sha,[m,s,d,source,x.tolist()])
        self.count[m]+=1
        series=self.c.bars[m,s]
        dates=self.dates.get((m,s),[])
        events=self.events.get((m,s),[])
        for h,v in zip(HORIZONS,y):
            expected=label(series,i,h)
            if (np.isfinite(expected)!=np.isfinite(v)) or (np.isfinite(v) and expected!=v) or np.isinf(v):
                raise ValueError("RAW_LABEL_DRIFT")
            if i+h>=len(self.c.calendar):
                bucket="right_censored"
            elif not np.isfinite(v):
                bucket="missing_price_or_volume_path"
            else:
                entry,end=self.c.calendar[i+1],self.c.calendar[i+h]
                selected=events[bisect_left(dates,entry):bisect_right(dates,end)]
                if not selected:
                    bucket="no_observed_event"
                elif selected[0][0]==entry:
                    bucket="entry_day_event_excluded"
                else:
                    keys=[(m,s,day,t) for day,t in selected]
                    if any(z not in self.cash for z in keys) or len({z[2] for z in keys})!=len(keys):
                        bucket="unresolved_holding_event"
                    else:
                        bucket="strict_cash_scenario"
                        amount=sum((self.cash[z] for z in keys),Fraction(0))
                        entry_price=Fraction(int(series[i+1,0]),10000)
                        raw=Fraction(int(series[i+h,1]),int(series[i+1,0]))-1
                        delta=amount/entry_price
                        scenario=raw+delta
                        self.delta[m,h]+=round(delta*1_000_000)
                        self.used[h].update(keys)
                        self.scenario_sha[h].update(enc([m,s,d,h,raw.numerator,raw.denominator,scenario.numerator,scenario.denominator])+b"\n")
            self.buckets[m,h][bucket]+=1
            self.years[m,h,d[:4]][bucket]+=1
    def report(self,proof):
        lag=next(s for s in proof["scenarios"] if s["lag_reference_sessions"]==1)
        if (lag["joined_rows"],lag["keyed_feature_sha256"],self.sha.hexdigest())!=(TOTAL,FEATURE_SHA,FEATURE_SHA):
            raise ValueError("PINNED_FEATURE_DRIFT")
        result={}
        for m,p in COUNTS.items():
            if self.count[m]!=p[0]:
                raise ValueError("COHORT_DRIFT")
            result[m]={}
            for h,expected in zip(HORIZONS,p[1:]):
                c=self.buckets[m,h]
                if sum(c.values())!=p[0] or sum(c[k] for k in BUCKETS[2:])!=expected:
                    raise ValueError("LABEL_CONSERVATION")
                n=c["strict_cash_scenario"]
                result[m][str(h)]={"counts":{k:c[k] for k in BUCKETS},
                    "complete_raw_paths":expected,
                    "mean_cash_increment_percentage_points_rounded_per_path_ppm":self.delta[m,h]/n/10000 if n else None,
                    "by_year":{year:{k:self.years[m,h,year][k] for k in BUCKETS} for year in sorted({d[:4] for d in self.c.calendar})}}
        return {"markets":result,"distinct_cash_witnesses_used":{str(h):len(v) for h,v in self.used.items()},
                "cash_scenario_rational_sha256":{str(h):s.hexdigest() for h,s in self.scenario_sha.items()},
                "feature_sha256":FEATURE_SHA,"research_rows":TOTAL}

def run(root,calendar,key,*,audit_factory=None,on_action_row=None):
    events,_=frozen_events(root,calendar)
    if len(events)!=8223 or hashlib.sha256(enc(sorted(events))).hexdigest()!=FINAL_HASH:
        raise ValueError("PINNED_EVENTS")
    candidates,_=collect_expanded(root,events,on_action_row=on_action_row)
    c=Cohorts(calendar)
    witnesses=[]
    def prices(cb):
        def receive(row):
            c.price(row)
            cb(row)
        return verify(root/NAME,key,calendar,BASELINE,on_row=receive)
    proof=reconcile(candidates,calendar,prices,on_witnesses=witnesses.extend)
    if proof["price_footer"]["rows_sha256"]!=SNAPSHOT_HASH or proof["strict_cash_witness_sha256"]!=WITNESS_SHA or len(witnesses)!=sum(v["strict_cash_arithmetic_witness"] for v in proof["markets"].values()):
        raise ValueError("PINNED_CASH_WITNESSES")
    a=Audit(c,sorted(events),witnesses) if audit_factory is None else audit_factory(c,sorted(events),witnesses,candidates)
    joined=join_run(root,calendar,key,on_lag1=a.receive)
    return {"status":"EXPANDED_CHIP_LABEL_QUALITY_AUDIT_COMPLETE",**a.report(joined),
            "reference_sha256":EXPECTED_HASH,"event_identity_sha256":FINAL_HASH,"candidate_events":len(events),
            "strict_cash_witness_sha256":WITNESS_SHA,"strict_cash_witness_count":len(witnesses),
            "cash_scenario_only":True,"no_observed_event_not_action_free":True,
            "entry_day_events_excluded":True,"cash_accrual_not_payment_date":True,
            "no_dividend_reinvestment":True,"dividend_taxes_not_applied":True,
            "future_event_flags_not_model_features":True,"cash_entitlement_verified":False,
            "historical_publication_time_verified":False,"corporate_action_coverage_verified":False,
            "approved_total_return_rows":0,"approved_training_rows":0,"model_fit_runs":0,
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
