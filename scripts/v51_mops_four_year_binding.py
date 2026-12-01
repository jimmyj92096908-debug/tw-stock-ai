"""Four-year MOPS / frozen TWSE reported component binding, diagnostic only."""
import argparse
from collections import Counter
from decimal import Decimal
import hashlib
import json
from pathlib import Path

from scripts.v51_mops_multiyear import run as merge, read_bounded, MAX_REPORT, LIMIT
from scripts.v51_mops_frozen_roster import validate_roster
from scripts.v51_mops_observed_cash import OWNER_SHA
from scripts.v51_issuer_cash_binding import compare, COMPONENT_PIN
from scripts.v51_twse_cash_component_audit import Components, ComponentPriority, TARGET_SHA
from scripts.v51_expanded_chip_label_audit import run as audit_run, CASH_TYPE
from scripts.v51_issuer_depth import load_frozen_calendar
from scripts.v51_issuer_3416_cash_capture import write_json
from scripts.v51_research_snapshot import enc

PINS={2023:OWNER_SHA,
      2024:"5459ba7b7f68e5d588dadd7cde1c7f63b3eb2d100d2956c4e87ca5ff05d9186f",
      2025:"fabe546521523ab6d55a5bd5793c1860e5b7cb5a0f67175d43c2eca7a1207280",
      2026:"7f05e9404bc4bc523b1153ab02916aaae09baf4efe6467b8bba04b35a012584e"}

def pinned_merge(rows, files):
    if set(files)!=set(PINS):
        raise ValueError("FOUR_YEAR_FILES_REQUIRED")
    for year,raw in files.items():
        if hashlib.sha256(raw).hexdigest()!=PINS[year]:
            raise ValueError("ANNUAL_RAW_HASH_DRIFT "+str(year))
    m=merge(rows,files[2023],[(y,files[y],"cp950") for y in (2024,2025,2026)])
    if (m["candidate_count"],m["unresolved_count"],m["candidate_affected_paths"],
        m["baseline_events_now_unresolved"],m["candidate_events_by_ex_year"])!=(2523,10,{"5":8892,"20":41757},0,
            {"2023":592,"2024":638,"2025":608,"2026":685}):
        raise ValueError("FOUR_YEAR_REPLAY_DRIFT")
    return m

def amount_relation(mops,component):
    if mops is None:
        return "mops_unresolved"
    a=Decimal(mops)
    if not a.is_finite() or a<=0:
        raise ValueError("invalid MOPS cash")
    if component is None:
        return "exchange_component_missing"
    b=Decimal(component)
    if not b.is_finite() or b<=0:
        return "exchange_component_not_positive"
    if a==b:
        return "exact"
    if abs(a-b)<Decimal("0.000001"):
        return "sub_micro_ntd_difference"
    return "different"

class FourYearBinding(ComponentPriority):
    def __init__(self,c,e,w,v,components,roster,m):
        super().__init__(c,e,w,v,components)
        self.roster=roster
        self.m=m
    def report(self,proof):
        out=super().report(proof)
        if out["component_candidate_sha256"]!=COMPONENT_PIN or out["target_events_sha256"]!=TARGET_SHA:
            raise ValueError("FROZEN_COMPONENT_DRIFT")
        keys=validate_roster(self.roster)
        found={(r["stock_id"],r["ex_date"]):r for r in self.m["candidates"]}
        pending={(r["stock_id"],r["ex_date"]):r for r in self.m["unresolved"]}
        if set(found)&set(pending) or set(found)|set(pending)!=keys or len(found)!=2523 or len(pending)!=10:
            raise ValueError("MOPS_PARTITION_DRIFT")
        rows=[]
        for target in self.roster:
            sid,day=target["stock_id"],target["ex_date"]
            k=("twse",sid,day,CASH_TYPE)
            paths=self.targets.get(k)
            if paths is None or any(paths[h]!=target[f"affected_{h}d_paths"] for h in (5,20)):
                raise ValueError("PATH_DRIFT")
            evidence=found.get((sid,day))
            unresolved=pending.get((sid,day))
            if evidence is None:
                # compare needs a positive issuer amount; never invent one.
                from scripts.v51_twse_cash_component_audit import classify
                values=self.components.rows.get(k)
                status,_=classify(k,values,self.c)
                typ,component,prev,reference=next(iter(values)) if values and len(values)==1 else (None,None,None,None)
                r={"stock_id":sid,"ex_date":day,"exchange_type":typ,
                   "exchange_reported_component":None if component is None else format(component,"f"),
                   "exchange_prior_close":None if prev is None else format(prev,"f"),
                   "exchange_reference_price":None if reference is None else format(reference,"f"),
                   "exchange_arithmetic_status":status,"affected_5d_paths":paths[5],"affected_20d_paths":paths[20],
                   "new_cash_witness_approved":False}
                amount=None
            else:
                candidate=evidence["candidate"]
                amount=candidate["reported_common_cash_component_sum"]
                witness=evidence["source_witnesses"][0]
                r=compare(k,{"cash_ntd_per_share":amount,"raw_sha256":witness["source_raw_sha256"]},
                          self.components.rows.get(k),self.c,paths)
            relation=amount_relation(amount,r["exchange_reported_component"])
            r.update({"mops_reported_cash":amount,"amount_relation":relation,
                      "mops_evidence":evidence,"mops_unresolved":unresolved,
                      "strict_dual_arithmetic_candidate":relation=="exact" and r["exchange_arithmetic_status"]=="exchange_component_arithmetic_match",
                      "new_cash_witness_approved":False})
            rows.append(r)
        counts=Counter(r["amount_relation"] for r in rows)
        strict=[r for r in rows if r["strict_dual_arithmetic_candidate"]]
        path_counts={str(h):dict(Counter({s:sum(r[f"affected_{h}d_paths"] for r in rows if r["amount_relation"]==s) for s in counts})) for h in (5,20)}
        if sum(counts.values())!=2533 or any(sum(path_counts[str(h)].values())!=n for h,n in ((5,8925),(20,41919))):
            raise ValueError("BINDING_CONSERVATION")
        return {**out,"status":"FOUR_YEAR_MOPS_COMPONENT_BINDING_DIAGNOSTIC_COMPLETE",
                "four_year_raw_hashes_verified":True,"mops_candidate_count":len(found),
                "mops_unresolved_count":len(pending),"amount_relation_counts":dict(counts),
                "amount_relation_affected_paths":path_counts,
                "strict_dual_arithmetic_candidates":len(strict),
                "strict_dual_arithmetic_affected_paths":{str(h):sum(r[f"affected_{h}d_paths"] for r in strict) for h in (5,20)},
                "binding_rows_sha256":hashlib.sha256(enc(rows)).hexdigest(),
                "binding_rows":rows,"remaining_mops_events":[{"stock_id":r["stock_id"],"ex_date":r["ex_date"],
                    "reason":r["mops_unresolved"]["reason"],"source_problems":[w["record"]["reason"] for w in r["mops_unresolved"]["problem_witnesses"]],
                    "exchange_reported_component":r["exchange_reported_component"]} for r in rows if r["mops_unresolved"] is not None],
                "sub_micro_difference_is_not_verified_rounding":True,
                "prior_event_binding_recomputed":True,"new_cash_witnesses":0,
                "approved_total_return_rows":0,"approved_training_rows":0,"model_fit_runs":0,
                "cash_entitlement_verified":False,"historical_publication_time_verified":False,
                "corporate_action_coverage_verified":False,"owner_export_origin_independently_verified":False,
                "production_neon_writes":0,"line_messages_sent":0,"http_requests":0,"model_release":"BLOCKED"}

def main():
    p=argparse.ArgumentParser(description=__doc__)
    for name in ("root","calendar-supplement","vault","prior-report","output","csv-2023","csv-2024","csv-2025","csv-2026"):
        p.add_argument("--"+name,required=True,type=Path)
    a=p.parse_args()
    if a.output.exists():
        raise ValueError("output exists")
    rows=json.loads(read_bounded(a.prior_report,MAX_REPORT))["full_target_roster"]
    files={y:read_bounded(getattr(a,"csv_"+str(y)),LIMIT) for y in PINS}
    m=pinned_merge(rows,files)
    components=Components()
    from scripts.twse_archive_key_vault import load_archive_key_hex
    key=load_archive_key_hex(a.vault)
    try:
        result=audit_run(a.root,load_frozen_calendar(a.root,a.calendar_supplement),key,on_action_row=components.receive,
          audit_factory=lambda c,e,w,v:FourYearBinding(c,e,w,v,components,rows,m))
    finally:
        del key
    write_json(a.output,result)
    fields=("status","four_year_raw_hashes_verified","target_events_sha256","component_candidate_sha256",
            "mops_candidate_count","mops_unresolved_count","amount_relation_counts","amount_relation_affected_paths",
            "strict_dual_arithmetic_candidates","strict_dual_arithmetic_affected_paths","binding_rows_sha256",
            "remaining_mops_events","new_cash_witnesses","approved_training_rows","production_neon_writes","line_messages_sent","model_release")
    print(json.dumps({k:result[k] for k in fields},indent=2,ensure_ascii=True,allow_nan=False))

if __name__=="__main__":
    main()
