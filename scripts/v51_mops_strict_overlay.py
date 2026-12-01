"""Exact single-cash research outcome overlay; never approved training labels."""
import argparse
from bisect import bisect_left,bisect_right
from collections import Counter,defaultdict
from fractions import Fraction
import hashlib
import json
from pathlib import Path

import numpy as np
from scripts.v51_twse_cash_priority import Priority, CASH_TYPE
from scripts.v51_twse_cash_component_audit import TARGET_SHA
from scripts.v51_issuer_cash_binding import COMPONENT_PIN
from scripts.v51_expanded_chip_label_audit import run as audit_run
from scripts.v51_mops_multiyear import read_bounded
from scripts.v51_mops_four_year_binding import amount_relation
from scripts.v51_mops_frozen_roster import validate_roster
from scripts.v51_issuer_depth import load_frozen_calendar
from scripts.v51_issuer_3416_cash_capture import write_json
from scripts.v51_research_snapshot import enc

BINDING_PIN="2427fe7d59eaeb0d78bb168aa5f7b98cecf1d39424d24cc3c9b6db522ddb2a20"
EXPECTED={5:6603,20:30820}
MAX_BINDING=64*1024*1024

def selected_amount(r):
    if r["strict_dual_arithmetic_candidate"] is not True:
        return None
    if (r["amount_relation"]!="exact" or
        r["exchange_arithmetic_status"]!="exchange_component_arithmetic_match" or
        r["exchange_type"]!="息" or r["new_cash_witness_approved"] is not False or
        r["mops_unresolved"] is not None or
        amount_relation(r["mops_reported_cash"],r["exchange_reported_component"])!="exact"):
        raise ValueError("STRICT_EVIDENCE_DRIFT")
    v=Fraction(r["mops_reported_cash"])
    if v<=0 or Fraction(r["exchange_prior_close"])-Fraction(r["exchange_reference_price"])!=v or Fraction(r["saved_prior_close"])!=Fraction(r["exchange_prior_close"]):
        raise ValueError("STRICT_ARITHMETIC_DRIFT")
    return v

def validate_binding(report,roster):
    keys=validate_roster(roster)
    rows=report["binding_rows"]
    if (report["target_events_sha256"]!=TARGET_SHA or report["component_candidate_sha256"]!=COMPONENT_PIN
        or report["binding_rows_sha256"]!=BINDING_PIN or hashlib.sha256(enc(rows)).hexdigest()!=BINDING_PIN):
        raise ValueError("BINDING_HASH_DRIFT")
    if len(rows)!=len(keys) or {(r["stock_id"],r["ex_date"]) for r in rows}!=keys:
        raise ValueError("BINDING_ROSTER_DRIFT")
    approved={}
    for r,t in zip(rows,roster):
        if any(r[k]!=t[k] for k in ("stock_id","ex_date","affected_5d_paths","affected_20d_paths")):
            raise ValueError("BINDING_PATH_DRIFT")
        amount=selected_amount(r)
        if amount is not None:
            approved[("twse",r["stock_id"],r["ex_date"],CASH_TYPE)]=(amount,{h:r[f"affected_{h}d_paths"] for h in EXPECTED})
    if len(approved)!=1870 or any(sum(v[1][h] for v in approved.values())!=n for h,n in EXPECTED.items()):
        raise ValueError("STRICT_COUNT_DRIFT")
    return approved

def accrual(entry_scaled,exit_scaled,cash):
    if entry_scaled<=0 or exit_scaled<=0 or cash<=0:
        raise ValueError("nonpositive scenario input")
    entry=Fraction(entry_scaled,10000)
    raw=Fraction(exit_scaled,entry_scaled)-1
    delta=cash/entry
    return raw,raw+delta,delta

def rational(x):
    return [x.numerator,x.denominator]

def single_holding_event(m,s,entry,end,events,dates):
    selected=events[bisect_left(dates,entry):bisect_right(dates,end)]
    if len(selected)!=1 or selected[0][0]==entry or selected[0][1]!=CASH_TYPE:
        return None
    return (m,s,selected[0][0],selected[0][1])

class Overlay(Priority):
    def __init__(self,c,e,w,v,strict):
        super().__init__(c,e,w,v)
        self.strict=strict
        self.seen=defaultdict(Counter)
        self.rows={h:[] for h in EXPECTED}
        self.increments=Counter()
        self.year_counts=defaultdict(Counter)
    def receive(self,m,s,d,source,x,y):
        super().receive(m,s,d,source,x,y)
        if m!="twse":
            return
        i=self.c.index[d]
        series=self.c.bars[m,s]
        events=self.events.get((m,s),[])
        dates=self.dates.get((m,s),[])
        for h,v in zip((5,20),y):
            if not np.isfinite(v):
                continue
            entry,end=self.c.calendar[i+1],self.c.calendar[i+h]
            k=single_holding_event(m,s,entry,end,events,dates)
            if k not in self.strict:
                continue
            if k in self.cash:
                raise ValueError("OVERLAP_EXISTING_STRICT_WITNESS")
            cash,paths=self.strict[k]
            raw,scenario,delta=accrual(int(series[i+1,0]),int(series[i+h,1]),cash)
            self.seen[k][h]+=1
            self.increments[h]+=round(delta*1_000_000)
            self.year_counts[h][d[:4]]+=1
            self.rows[h].append([m,s,d,entry,end,k[2],rational(cash),rational(raw),rational(scenario)])
    def report(self,proof):
        out=super().report(proof)
        if out["target_events_sha256"]!=TARGET_SHA:
            raise ValueError("FROZEN_TARGET_DRIFT")
        for k,(cash,paths) in self.strict.items():
            if self.targets.get(k)!=Counter(paths) or any(self.seen[k][h]!=paths[h] for h in EXPECTED):
                raise ValueError("PER_EVENT_PATH_CONSERVATION")
        if any(len(self.rows[h])!=n for h,n in EXPECTED.items()):
            raise ValueError("TOTAL_PATH_CONSERVATION")
        return {**out,"strict_event_count":len(self.strict),"prior_binding_rows_sha256":BINDING_PIN,
                "overlay_path_counts":{str(h):len(self.rows[h]) for h in EXPECTED},
                "overlay_by_signal_year":{str(h):dict(self.year_counts[h]) for h in EXPECTED},
                "overlay_mean_cash_increment_percentage_points":{str(h):self.increments[h]/EXPECTED[h]/10000 for h in EXPECTED},
                "overlay_rows_sha256":{str(h):hashlib.sha256(enc(self.rows[h])).hexdigest() for h in EXPECTED},
                "overlay_columns":["market","stock_id","signal_date","entry_date","exit_date","ex_date","cash_fraction","raw_return_fraction","cash_accrual_return_fraction"],
                "overlay_rows":{str(h):self.rows[h] for h in EXPECTED},
                "outcome_overlay_only":True,"unchanged_raw_label_baseline":True,
                "binding_digest_reverified_not_independent_origin":True,
                "new_cash_witnesses":0}

def main():
    p=argparse.ArgumentParser(description=__doc__)
    for name in ("root","calendar-supplement","vault","prior-report","binding-report","output"):
        p.add_argument("--"+name,required=True,type=Path)
    a=p.parse_args()
    if a.output.exists():
        raise ValueError("output exists")
    roster=json.loads(read_bounded(a.prior_report,MAX_BINDING))["full_target_roster"]
    strict=validate_binding(json.loads(read_bounded(a.binding_report,MAX_BINDING)),roster)
    from scripts.twse_archive_key_vault import load_archive_key_hex
    key=load_archive_key_hex(a.vault)
    try:
        result=audit_run(a.root,load_frozen_calendar(a.root,a.calendar_supplement),key,
                         audit_factory=lambda c,e,w,v:Overlay(c,e,w,v,strict))
    finally:
        del key
    result["status"]="STRICT_MOPS_CASH_ACCRUAL_OVERLAY_RESEARCH_ONLY"
    write_json(a.output,result)
    fields=("status","research_rows","strict_event_count","prior_binding_rows_sha256","overlay_path_counts",
            "overlay_by_signal_year","overlay_mean_cash_increment_percentage_points","overlay_rows_sha256",
            "feature_sha256","approved_total_return_rows","approved_training_rows","model_fit_runs",
            "production_neon_writes","line_messages_sent","model_release")
    print(json.dumps({k:result[k] for k in fields},indent=2,allow_nan=False))

if __name__=="__main__":
    main()
