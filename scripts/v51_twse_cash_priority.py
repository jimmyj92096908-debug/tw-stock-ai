"""Prioritize independent cash-amount evidence by affected model outcome paths.

Read-only exact cohort replay. No inference of payout from ex-reference differences.
"""
import argparse
from bisect import bisect_left,bisect_right
from collections import Counter,defaultdict
import hashlib
import json
from pathlib import Path
import numpy as np
from scripts.v51_expanded_chip_label_audit import Audit,run as audit_run,CASH_TYPE
from scripts.v51_paired_ridge_research import HORIZONS
from scripts.v51_research_snapshot import enc
from scripts.v51_issuer_depth import load_frozen_calendar

EXPECTED={5:10394,20:48765}
SCENARIO_HASH={"5":"e7d66d0d0b6c34b4150df167332b49fc24b025883555729908cb106cf00b58ea",
               "20":"3cdfe2dae64720fc3d0e5a4cd11307ab1cef10fa775f838d570dbb05880d3231"}

def gap(values):
    if not values:
        return "no_economic_row"
    if len(values)!=1:
        return "economic_row_conflict"
    cash,prev,ref,bonus,rights=next(iter(values))
    if cash is None or cash<=0:
        return "missing_explicit_positive_cash"
    if prev is None or ref is None or min(prev,ref)<=0:
        return "missing_reference_prices"
    if bonus!=0 or rights!=0:
        return "zero_share_components_unverified"
    if prev-ref!=cash:
        return "reference_arithmetic_mismatch"
    return "prior_bar_or_other_witness_gap"

class Priority(Audit):
    def __init__(self,c,events,witnesses,candidates):
        super().__init__(c,events,witnesses)
        self.candidates=candidates
        self.reasons=defaultdict(Counter)
        self.targets=defaultdict(Counter)
    def receive(self,m,s,d,source,x,y):
        super().receive(m,s,d,source,x,y)
        if m!="twse":
            return
        i=self.c.index[d]
        dates=self.dates.get((m,s),[])
        events=self.events.get((m,s),[])
        for h,v in zip(HORIZONS,y):
            if not np.isfinite(v):
                continue
            entry,end=self.c.calendar[i+1],self.c.calendar[i+h]
            selected=events[bisect_left(dates,entry):bisect_right(dates,end)]
            if not selected or selected[0][0]==entry:
                continue
            keys=[(m,s,day,t) for day,t in selected]
            if all(k in self.cash for k in keys) and len({k[2] for k in keys})==len(keys):
                continue
            # Target only exactly one observed pure cash event. More complex
            # paths cannot be resolved solely by one independent cash amount.
            if len(keys)!=1:
                reason="multiple_observed_events"
            elif keys[0][3]!=CASH_TYPE:
                reason="single_non_cash_event"
            else:
                k=keys[0]
                reason=gap(self.candidates.get(k))
                self.targets[k][h]+=1
            self.reasons[h][reason]+=1
    def report(self,proof):
        out=super().report(proof)
        if out["cash_scenario_rational_sha256"]!=SCENARIO_HASH:
            raise ValueError("CASH_SCENARIO_DRIFT")
        for h,n in EXPECTED.items():
            if self.buckets["twse",h]["unresolved_holding_event"]!=n or sum(self.reasons[h].values())!=n:
                raise ValueError("UNRESOLVED_PATH_CONSERVATION")
            if sum(v[h] for v in self.targets.values())!=n-self.reasons[h]["multiple_observed_events"]-self.reasons[h]["single_non_cash_event"]:
                raise ValueError("TARGET_PATH_CONSERVATION")
        rows=[]
        for k,v in self.targets.items():
            reason=gap(self.candidates.get(k))
            rows.append({"stock_id":k[1],"ex_date":k[2],"gap":reason,
                         "affected_5d_paths":v[5],"affected_20d_paths":v[20]})
        rows.sort(key=lambda r:(-r["affected_20d_paths"],-r["affected_5d_paths"],r["ex_date"],r["stock_id"]))
        top=rows[:24]
        return {**out,"twse_unresolved_path_reasons":{str(h):dict(v) for h,v in self.reasons.items()},
                "single_cash_target_events":len(rows),
                "target_event_counts_by_gap":dict(Counter(r["gap"] for r in rows)),
                "target_events_sha256":hashlib.sha256(enc(rows)).hexdigest(),
                "priority_24_events":top,
                "priority_24_affected_paths":{str(h):sum(r["affected_"+str(h)+"d_paths"] for r in top) for h in HORIZONS},
                "priority_is_path_count_not_model_performance":True,
                "path_counts_not_guaranteed_recoverable_labels":True}

def run(root,calendar,key):
    out=audit_run(root,calendar,key,audit_factory=Priority)
    return {**out,"status":"TWSE_CASH_EVIDENCE_PRIORITY_COMPLETE",
            "independent_cash_amounts_retrieved":0,"new_cash_witnesses":0,
            "no_reference_difference_used_as_cash_amount":True}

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
