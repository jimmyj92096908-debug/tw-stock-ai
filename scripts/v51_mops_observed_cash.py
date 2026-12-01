"""Replay the observed 19-column MOPS t108sb27 export, candidate evidence only."""
import argparse
from collections import Counter, defaultdict
from datetime import date, time
from decimal import Decimal
import hashlib
import json
from pathlib import Path
import re

from scripts.v51_mops_annual_cash_import import (
    decode_rows, parse_day, amount, LIMIT, EXPECTED, PIN, SOURCE, TARGETS,
)
from scripts.v51_issuer_3416_cash_capture import write_json

HEADER=("公司代號","公司名稱","股利所屬期間","權利分派基準日",
        "股票股利-盈餘轉增資配股(元/股)","股票股利-資本公積轉增資配股(元/股)",
        "股票股利-除權交易日","現金股利-盈餘分配之股東現金股利(元/股)",
        "現金股利-法定盈餘公積、資本公積發放之現金(元/股)",
        "現金股利-特別股配發現金股利(元/股)","現金股利-除息交易日",
        "現金股利-現金股利發放日","現金增資總股數(股)","現金增資認股比率(%)",
        "現金增資認購價(元/股)","參加分派總股數","公告日期","公告時間","普通股每股面額")
OWNER_SHA="ff899847b2f0087abd33f0e4d2ba4974989c57e9aa9b8635ed9d12ee460433b2"

def optional_cash(s):
    return None if not s.strip() else amount(s)

def parse_candidate(r, sid, day, number):
    if not r[1].strip() or not r[2].strip():
        raise ValueError("company name and dividend period required")
    record, pay, announced=map(parse_day,(r[3],r[11],r[16]))
    if not day<=record<=pay:
        raise ValueError("ex/record/payment date order conflict")
    if not re.fullmatch(r"[0-9]{2}:[0-9]{2}:[0-9]{2}",r[17].strip()):
        raise ValueError("announcement time missing or malformed")
    clock=time.fromisoformat(r[17].strip())
    components=[optional_cash(r[i]) for i in (7,8,9)]
    if components[2] is not None and components[2]!=0:
        raise ValueError("preferred share cash present")
    total=sum((v for v in components[:2] if v is not None),Decimal(0))
    if total<=0:
        raise ValueError("positive explicitly reported common cash required")
    stock=[optional_cash(r[i]) for i in (4,5)]
    if any(v is not None and v>0 for v in stock) or r[6].strip():
        raise ValueError("stock dividend or ex-right date present; separate review")
    if any(r[i].strip() for i in (12,13,14)):
        raise ValueError("capital increase fields present; separate review")
    shares=r[15].strip()
    if not re.fullmatch(r"(?:[0-9]+|[0-9]{1,3}(?:,[0-9]{3})+)",shares) or int(shares.replace(",",""))<=0:
        raise ValueError("participating shares absent or invalid")
    exchange=EXPECTED.get(sid) if (sid,day) in TARGETS else None
    return {"stock_id":sid,"market_assumed_from_owner_selection":"twse","ex_date":day,
            "company_name":r[1],"dividend_period":r[2],"record_date":record,"payment_date":pay,
            "announcement_local_date":announced,"announcement_local_time":clock.isoformat(),
            "announcement_before_ex_date":announced<day,
            "reported_common_cash_component_sum":format(total,"f"),
            "cash_components_reported":[None if v is None else format(v,"f") for v in components],
            "blank_components_not_verified_zero":any(v is None for v in components),
            "participating_shares":int(shares.replace(",","")),
            "exchange_component_previously_reported":exchange,
            "exact_exchange_match":None if exchange is None else total==Decimal(exchange),
            "source_record_number":number,"source_row":r,
            "historical_publication_time_verified":False,"new_cash_witness_approved":False}

def sid_header_like(row):
    return any(c.strip() in ("公司代號","公司名稱","現金股利-除息交易日") for c in row)

def review(raw,encoding="cp950",*,target_keys=None):
    rows=decode_rows(raw,encoding)
    if not rows or tuple(rows[0])!=HEADER:
        raise ValueError("observed 19-column header mismatch")
    target_keys=set(TARGETS if target_keys is None else target_keys)
    target_ids={s for s,d in target_keys}
    if not target_keys or any(not re.fullmatch(r"[0-9]{4}",sid) or sid=="1589" or parse_day(day)!=day for sid,day in target_keys):
        raise ValueError("invalid target event roster")
    grouped=defaultdict(list); bad=defaultdict(list); inventory=Counter()
    repeated_header_records=[]
    for i,r in enumerate(rows[1:],2):
        if not r or not any(c.strip() for c in r):
            inventory["empty_records"]+=1
            continue
        if tuple(r)==HEADER:
            repeated_header_records.append(i)
            inventory["repeated_header_records"]+=1
            continue
        if sid_header_like(r):
            raise ValueError("changed or malformed repeated header")
        sid=r[0].strip()
        if len(r)!=len(HEADER):
            inventory["malformed_width"]+=1
            if sid in target_ids:
                bad[sid].append(i)
            continue
        if not re.fullmatch(r"[0-9]{4}",sid):
            inventory["non_four_digit_codes"]+=1
            continue
        if sid=="1589":
            inventory["excluded_1589"]+=1
            continue
        inventory["four_digit_rows_not_roster_approved"]+=1
        if sid not in target_ids:
            continue
        inventory["priority_company_rows"]+=1
        if not r[10].strip():
            continue
        try:
            day=parse_day(r[10])
        except ValueError:
            bad[sid].append(i)
            continue
        if (sid,day) in target_keys:
            grouped[(sid,day)].append((i,r))
    candidates=[]; unresolved=[]
    for sid,day in sorted(target_keys):
        records=grouped[(sid,day)]
        problem=None
        if bad[sid]:
            problem="malformed target company records"
        elif not records:
            problem="no matching cash ex date in export"
        elif len(records)!=1:
            problem="duplicate or revision records; no automatic selection"
        else:
            i,r=records[0]
            try:
                candidates.append(parse_candidate(r,sid,day,i))
            except ValueError as exc:
                problem=str(exc)
        if problem:
            unresolved.append({"stock_id":sid,"ex_date":day,"reason":problem,
                               "matching_records":[i for i,r in records],"malformed_records":bad[sid],
                               "matching_source_rows":[r for i,r in records]})
    sha=hashlib.sha256(raw).hexdigest()
    return {"status":"MOPS_OBSERVED_SCHEMA_CANDIDATE_REVIEW_ONLY",
            "source_url_claimed_by_owner":SOURCE,"source_raw_sha256":sha,
            "matches_owner_inspected_sha256":sha==OWNER_SHA,"csv_records":len(rows),
            "source_header":list(HEADER),"inventory":dict(inventory),
            "header_record_numbers":[1,*repeated_header_records],
            "non_header_csv_records":len(rows)-1-len(repeated_header_records),
            "priority_roster_size":len(target_keys),"prior_target_sha256":PIN if target_keys==set(TARGETS) else None,
            "target_scope":"priority_24" if target_keys==set(TARGETS) else "caller_supplied_unverified_roster",
            "candidate_count":len(candidates),"exact_exchange_matches":sum(r["exact_exchange_match"] is True for r in candidates),
            "candidates":candidates,"unresolved":unresolved,
            "blank_is_not_verified_zero":True,"owner_export_origin_independently_verified":False,
            "historical_publication_time_verified":False,"prior_event_binding_recomputed":False,
            "cash_entitlement_verified":False,"corporate_action_coverage_verified":False,
            "new_cash_witnesses":0,"approved_total_return_rows":0,"approved_training_rows":0,
            "model_fit_runs":0,"http_requests":0,"production_neon_writes":0,
            "line_messages_sent":0,"model_release":"BLOCKED"}

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--source",required=True,type=Path)
    p.add_argument("--output",required=True,type=Path)
    a=p.parse_args()
    with a.source.open("rb") as f:
        raw=f.read(LIMIT+1)
    if hashlib.sha256(raw).hexdigest()!=OWNER_SHA:
        raise ValueError("owner inspected CSV hash mismatch")
    report=review(raw)
    if report["csv_records"]!=986:
        raise ValueError("owner inspected record count mismatch")
    write_json(a.output,report)
    print(json.dumps(report,indent=2,ensure_ascii=True,allow_nan=False))

if __name__=="__main__":
    main()
