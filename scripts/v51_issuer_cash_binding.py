"""Offline issuer/exchange event binding; diagnostic only, not label approval."""
import argparse
from decimal import Decimal
import json
from pathlib import Path
from scripts.v51_issuer_cash_batch import batch, TARGETS
from scripts.v51_twse_cash_component_audit import Components, ComponentPriority, classify
from scripts.v51_expanded_chip_label_audit import run as audit_run
from scripts.v51_twse_cash_priority import CASH_TYPE
from scripts.v51_issuer_depth import load_frozen_calendar

PINS = {"3416":"c5f3e14bff3df81aad83c980ac0bb7c61e38684d5e689d69f168cb1a825b1ff1",
        "2357":"596806420b2d9cea3954a934573a1a9b8f3777e2b3eec402edbfc7be0d71df94",
        "3045":"29d0c0786d8dd7547b42ebff91a8bd8e3f26e000742de477f1c0b40db70d76a6"}
COMPONENT_PIN="aa4d7b0ef646a8f3e8a643345140f6f060104f920c5cceb0fe9e9f02bdee64fe"

def validated_candidates(report):
    rows=report["candidates"]
    if report["errors"] or len(rows)!=3 or report["http_request_attempts"]!=0:
        raise ValueError("INCOMPLETE_OFFLINE_RECEIPTS")
    out={}
    for r in rows:
        sid=r["stock_id"]
        k=("twse",sid,r["ex_date"],CASH_TYPE)
        if (r["market"]!="twse" or (sid,k[2]) not in TARGETS or
            sid not in PINS or r["raw_sha256"]!=PINS[sid] or
            not r["receipt_content_consistency_verified"] or k in out):
            raise ValueError("ISSUER_PIN_DRIFT")
        amount=Decimal(r["cash_ntd_per_share"])
        if not amount.is_finite() or amount<=0:
            raise ValueError("INVALID_ISSUER_AMOUNT")
        out[k]=r
    if {k[1] for k in out}!=set(PINS):
        raise ValueError("ISSUER_ROSTER_DRIFT")
    return out

def money(x):
    return None if x is None else format(x,"f")

def compare(k,issuer,values,c,paths):
    amount=Decimal(issuer["cash_ntd_per_share"])
    status,approved_component=classify(k,values,c)
    typ,component,prev,ref=next(iter(values)) if values and len(values)==1 else (None,None,None,None)
    # Only explicitly reported component or issuer amount is used; price difference is diagnostic.
    difference=prev-ref if prev is not None and ref is not None else None
    m,s,d,_=k
    i=c.index.get(d)
    bars=c.bars.get((m,s))
    prior_close=(Decimal(int(bars[i-1,1]))/10000 if bars is not None and i is not None and i>0 and bars[i-1,1]>0 else None)
    if status=="exchange_component_arithmetic_match" and amount==approved_component:
        result="issuer_exchange_and_price_arithmetic_match"
    elif component is not None and component!=amount:
        result="issuer_exchange_amount_conflict"
    else:
        result="issuer_amount_present_reference_or_bar_unresolved"
    return {"stock_id":s,"ex_date":d,"issuer_amount":money(amount),
            "issuer_raw_sha256":issuer["raw_sha256"],"exchange_type":typ,
            "exchange_reported_component":money(component),"exchange_prior_close":money(prev),
            "exchange_reference_price":money(ref),"saved_prior_close":money(prior_close),
            "reference_difference_diagnostic_only":money(difference),
            "issuer_equals_reported_component":None if component is None else amount==component,
            "exchange_arithmetic_status":status,"binding_status":result,
            "affected_5d_paths":paths[5],"affected_20d_paths":paths[20],
            "stock_dividend_reported":issuer.get("stock_dividend_reported",issuer.get("stock_dividend_ntd")),
            "new_cash_witness_approved":False}

class Binding(ComponentPriority):
    def __init__(self,c,e,w,v,components,issuers):
        super().__init__(c,e,w,v,components)
        self.issuers=issuers
    def report(self,proof):
        out=super().report(proof)
        if out["component_candidate_sha256"]!=COMPONENT_PIN:
            raise ValueError("COMPONENT_PIN_DRIFT")
        roster={(r["stock_id"],r["ex_date"]) for r in out["priority_24_events"]}
        if roster!=TARGETS:
            raise ValueError("PRIORITY_ROSTER_DRIFT")
        rows=[]
        for k,r in sorted(self.issuers.items()):
            if k not in self.targets or self.targets[k][5]!=4 or self.targets[k][20]!=19:
                raise ValueError("TARGET_PATH_DRIFT")
            rows.append(compare(k,r,self.components.rows.get(k),self.c,self.targets[k]))
        return {**out,"issuer_binding_rows":rows,
                "prior_event_binding_recomputed":True,
                "issuer_candidates_bound":len(rows),
                "affected_5d_paths_recomputed":sum(r["affected_5d_paths"] for r in rows),
                "affected_20d_paths_recomputed":sum(r["affected_20d_paths"] for r in rows),
                "issuer_exchange_arithmetic_matches":sum(r["binding_status"]=="issuer_exchange_and_price_arithmetic_match" for r in rows),
                "receipt_independently_authenticated":False,
                "new_cash_witnesses":0}

def run(root,calendar,key,batch_dir,prior):
    issuers=validated_candidates(batch(batch_dir,prior))
    components=Components()
    result=audit_run(root,calendar,key,on_action_row=components.receive,
        audit_factory=lambda c,e,w,v:Binding(c,e,w,v,components,issuers))
    return {**result,"status":"ISSUER_BATCH_EVENT_BINDING_DIAGNOSTIC_COMPLETE"}

if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    for name in ("root","calendar-supplement","vault","batch-dir","prior-3416"):
        p.add_argument("--"+name,type=Path,required=True)
    a=p.parse_args()
    from scripts.twse_archive_key_vault import load_archive_key_hex
    key=load_archive_key_hex(a.vault)
    try:
        print(json.dumps(run(a.root,load_frozen_calendar(a.root,a.calendar_supplement),key,a.batch_dir,a.prior_3416),indent=2,ensure_ascii=True,allow_nan=False))
    finally:
        del key
