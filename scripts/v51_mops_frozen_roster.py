"""Read-only full frozen TWSE cash target roster export and pinned MOPS CSV join."""
import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
import re

from scripts.v51_twse_cash_priority import Priority, gap
from scripts.v51_expanded_chip_label_audit import run as audit_run, CASH_TYPE
from scripts.v51_twse_cash_component_audit import TARGET_SHA
from scripts.v51_research_snapshot import enc
from scripts.v51_issuer_depth import load_frozen_calendar
from scripts.v51_mops_observed_cash import review, OWNER_SHA, LIMIT, TARGETS, parse_day
from scripts.v51_issuer_3416_cash_capture import write_json

TOTAL=2533
PATHS=(8925,41919)

def sort_key(r):
    return (-r["affected_20d_paths"],-r["affected_5d_paths"],r["ex_date"],r["stock_id"])

def validate_roster(rows):
    if not isinstance(rows,list) or len(rows)!=TOTAL:
        raise ValueError("FULL_TARGET_COUNT")
    keys=set()
    for r in rows:
        if not isinstance(r,dict) or set(r)!={"stock_id","ex_date","gap","affected_5d_paths","affected_20d_paths"}:
            raise ValueError("TARGET_SCHEMA")
        sid,day=r["stock_id"],r["ex_date"]
        if not isinstance(sid,str) or not re.fullmatch(r"[0-9]{4}",sid) or sid=="1589" or not isinstance(day,str) or parse_day(day)!=day:
            raise ValueError("TARGET_IDENTITY")
        if (sid,day) in keys or r["gap"]!="missing_explicit_positive_cash":
            raise ValueError("TARGET_DUPLICATE_OR_GAP")
        keys.add((sid,day))
        for k in ("affected_5d_paths","affected_20d_paths"):
            if type(r[k]) is not int or r[k]<0:
                raise ValueError("TARGET_PATH_COUNT")
        if not (r["affected_5d_paths"] or r["affected_20d_paths"]):
            raise ValueError("TARGET_ZERO_PATHS")
    if rows!=sorted(rows,key=sort_key):
        raise ValueError("TARGET_ORDER")
    if tuple(sum(r[k] for r in rows) for k in ("affected_5d_paths","affected_20d_paths"))!=PATHS:
        raise ValueError("TARGET_PATH_CONSERVATION")
    if {(r["stock_id"],r["ex_date"]) for r in rows[:24]}!=set(TARGETS):
        raise ValueError("PRIORITY_ROSTER_DRIFT")
    if hashlib.sha256(enc(rows)).hexdigest()!=TARGET_SHA:
        raise ValueError("FULL_TARGET_HASH")
    return keys

class FullPriority(Priority):
    def report(self,proof):
        out=super().report(proof)
        rows=[]
        for k,v in self.targets.items():
            if k[0]!="twse" or k[3]!=CASH_TYPE:
                raise ValueError("TARGET_MARKET_OR_TYPE")
            rows.append({"stock_id":k[1],"ex_date":k[2],"gap":gap(self.candidates.get(k)),
                         "affected_5d_paths":v[5],"affected_20d_paths":v[20]})
        rows.sort(key=sort_key)
        validate_roster(rows)
        if out["target_events_sha256"]!=TARGET_SHA or out["priority_24_events"]!=rows[:24]:
            raise ValueError("AUDIT_PARITY")
        return {**out,"full_target_roster":rows}

def join_pinned(raw,rows):
    keys=validate_roster(rows)
    if hashlib.sha256(raw).hexdigest()!=OWNER_SHA:
        raise ValueError("OWNER_CSV_HASH")
    result=review(raw,target_keys=keys)
    if result["csv_records"]!=986:
        raise ValueError("OWNER_CSV_COUNT")
    matched={(r["stock_id"],r["ex_date"]) for r in result["candidates"]}
    unresolved={(r["stock_id"],r["ex_date"]) for r in result["unresolved"]}
    if matched & unresolved or matched | unresolved != keys or len(matched)!=len(result["candidates"]) or len(unresolved)!=len(result["unresolved"]):
        raise ValueError("JOIN_ROSTER_CONSERVATION")
    path_counts={}
    for h in (5,20):
        path_counts[str(h)]=sum(r[f"affected_{h}d_paths"] for r in rows if (r["stock_id"],r["ex_date"]) in matched)
    return {**result,"target_scope":"full_frozen_twse_cash_gap_roster","priority_roster_size":24,
            "full_target_roster_size":len(keys),"prior_target_sha256":TARGET_SHA,
            "candidate_events_by_ex_year":dict(Counter(day[:4] for sid,day in matched)),
            "target_events_by_ex_year":dict(Counter(day[:4] for sid,day in keys)),
            "unresolved_events_by_ex_year":dict(Counter(day[:4] for sid,day in unresolved)),
            "candidate_affected_paths":path_counts,
            "path_counts_not_guaranteed_recoverable_labels":True,
            "prior_event_binding_recomputed":True,
            "unmatched_in_this_export_not_proof_of_no_event":True,
            "full_year_market_coverage_verified":False}

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--root",required=True,type=Path)
    p.add_argument("--calendar-supplement",required=True,type=Path)
    p.add_argument("--vault",required=True,type=Path)
    p.add_argument("--source",required=True,type=Path)
    p.add_argument("--output",required=True,type=Path)
    a=p.parse_args()
    if a.output.exists():
        raise ValueError("output already exists")
    with a.source.open("rb") as f:
        raw=f.read(LIMIT+1)
    if hashlib.sha256(raw).hexdigest()!=OWNER_SHA:
        raise ValueError("OWNER_CSV_HASH")
    preview=review(raw)
    if preview["csv_records"]!=986:
        raise ValueError("OWNER_CSV_COUNT")
    from scripts.twse_archive_key_vault import load_archive_key_hex
    key=load_archive_key_hex(a.vault)
    try:
        audit=audit_run(a.root,load_frozen_calendar(a.root,a.calendar_supplement),key,audit_factory=FullPriority)
    finally:
        del key
    rows=audit.pop("full_target_roster")
    result=join_pinned(raw,rows)
    write_json(a.output,{"audit":audit,"full_target_roster":rows,"mops_review":result})
    summary={k:result[k] for k in ("target_scope","full_target_roster_size","prior_target_sha256","source_raw_sha256",
            "csv_records","header_record_numbers","candidate_count","exact_exchange_matches","candidate_events_by_ex_year",
            "target_events_by_ex_year","unresolved_events_by_ex_year","candidate_affected_paths","model_release",
            "approved_training_rows","production_neon_writes","line_messages_sent")}
    print(json.dumps(summary,indent=2,ensure_ascii=True,allow_nan=False))

if __name__=="__main__":
    main()
