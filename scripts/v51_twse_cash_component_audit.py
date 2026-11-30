"""TWSE reported combined rights/cash component diagnostic for pure ex-dividend rows.

Never infer payout from a price difference. A published exchange component
is not independent issuer cash confirmation, entitlement or an approved label.
"""
import argparse
from collections import Counter,defaultdict
from decimal import Decimal
import hashlib
import json
from pathlib import Path
from scripts.v51_expanded_chip_label_audit import run as audit_run
from scripts.v51_twse_cash_priority import Priority,CASH_TYPE
from scripts.v51_cash_action_evidence import number,PREV,REF
from scripts.v51_action_receipt_review import choose,TYPES
from scripts.v51_research_snapshot import enc
from scripts.v51_issuer_depth import load_frozen_calendar

TARGET_SHA="123cbe71bdd2a0b5a3ccc5e2a765c9e771e1832d6829c4eca4744a1473d8c514"
COMPONENT=("權值+息值","權值＋息值")
EXPECTED={5:8925,20:41919}

class Components:
    def __init__(self):
        self.rows=defaultdict(set)
        self.fields=Counter()
    def receive(self,k,r):
        if k[0]!="twse" or k[3]!=CASH_TYPE:
            return
        raw_type=str(choose(r,TYPES) or "").strip()
        component=number(choose(r,COMPONENT))
        prev=number(choose(r,PREV))
        ref=number(choose(r,REF))
        self.rows[k].add((raw_type,component,prev,ref))
        self.fields[",".join(sorted(r))]+=1

def classify(k,values,c):
    if not values:
        return "no_bound_component_row",None
    if len(values)!=1:
        return "component_row_conflict",None
    typ,amount,prev,ref=next(iter(values))
    if typ!="息":
        return "not_exact_pure_cash_type",None
    if amount is None or amount<=0:
        return "no_reported_positive_component",None
    if prev is None or ref is None or min(prev,ref)<=0:
        return "reference_missing",None
    if prev-ref!=amount:
        return "component_reference_mismatch",None
    m,s,d,_=k
    i=c.index.get(d)
    series=c.bars.get((m,s))
    if series is None or i is None or i<1 or not (series[i-1]>0).all() or not (series[i]>0).all():
        return "missing_prior_or_event_bar",None
    if Decimal(int(series[i-1,1]))/10000!=prev:
        return "prior_close_mismatch",None
    return "exchange_component_arithmetic_match",amount

class ComponentPriority(Priority):
    def __init__(self,c,events,witnesses,candidates,components):
        super().__init__(c,events,witnesses,candidates)
        self.components=components
    def report(self,proof):
        out=super().report(proof)
        if out["target_events_sha256"]!=TARGET_SHA or len(self.targets)!=2533:
            raise ValueError("TARGET_DRIFT")
        counts=Counter()
        paths=defaultdict(Counter)
        rows=[]
        top={(r["stock_id"],r["ex_date"]) for r in out["priority_24_events"]}
        top_rows=[]
        for k,v in sorted(self.targets.items()):
            status,amount=classify(k,self.components.rows.get(k),self.c)
            counts[status]+=1
            for h in (5,20):
                paths[h][status]+=v[h]
            r={"stock_id":k[1],"ex_date":k[2],"status":status,
               "exchange_component_ntd_candidate":format(amount,"f") if amount is not None else None,
               "affected_5d_paths":v[5],"affected_20d_paths":v[20]}
            rows.append(r)
            if (k[1],k[2]) in top:
                top_rows.append(r)
        if sum(counts.values())!=2533 or any(sum(paths[h].values())!=n for h,n in EXPECTED.items()) or len(top_rows)!=24:
            raise ValueError("COMPONENT_CONSERVATION")
        return {**out,"component_event_counts":dict(counts),
            "component_affected_paths":{str(h):dict(v) for h,v in paths.items()},
            "component_candidate_sha256":hashlib.sha256(enc(rows)).hexdigest(),
            "priority_24_component_review":top_rows,
            "twse_cash_source_field_shapes":dict(self.components.fields),
            "exchange_component_not_independent_issuer_amount":True,
            "no_new_cash_witnesses_approved":True}

def run(root,calendar,key):
    c=Components()
    out=audit_run(root,calendar,key,on_action_row=c.receive,
                  audit_factory=lambda a,e,w,v:ComponentPriority(a,e,w,v,c))
    return {**out,"status":"TWSE_CASH_COMPONENT_DIAGNOSTIC_COMPLETE",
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
        print(json.dumps(run(a.root,load_frozen_calendar(a.root,a.calendar_supplement),key),indent=2,ensure_ascii=True,allow_nan=False))
    finally:
        del key
