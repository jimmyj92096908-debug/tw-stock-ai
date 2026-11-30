"""Receipt-period and explicit cash arithmetic witnesses against frozen price data.

These are candidate economic witnesses only, not complete corporate-action coverage
or shareholder entitlement, and never adjusted prices or approved training labels.
"""
import argparse
from collections import Counter,defaultdict
from datetime import date
from decimal import Decimal,InvalidOperation
import hashlib
import json
from pathlib import Path
import re
from scripts.v51_action_receipt_review import (
    source_of,tables,event,choose,CASH,CODES,EX_DATES,RED_DATES,
    _parse_official_event_date,MAX_FILE,MAX_TOTAL)
from scripts.v51_archive_reconcile import _is_reparse
from scripts.v51_action_cache_inventory import START,END
from scripts.v51_research_snapshot import verify,NAME,BASELINE,enc
from scripts.v51_technical_research import SNAPSHOT_HASH
from scripts.v51_issuer_depth import load_frozen_calendar,EXPECTED_HASH
from scripts.v51_action_receipt_review import audit

EVENT_HASH="bb444677cfe19e2d998aa2417472471c178fb734be632c9371244432314753d9"
PREV=("除權息前收盤價","除權息前一日收盤價")
REF=("除權息參考價","除權參考價")
BONUS=("每仟股無償配股",)
RIGHTS=("現金增資股數",)
FOLDERS={"official-action-cache":"twse","official-tpex-action-cache":"tpex"}

def number(x):
    if not isinstance(x,(str,int,float)) or isinstance(x,bool):
        return None
    v=str(x).strip()
    if not re.fullmatch(r"(?:[0-9]{1,12}|[0-9]{1,3}(?:,[0-9]{3}){1,3})(?:\.[0-9]{1,8})?",v):
        return None
    try:
        y=Decimal(v.replace(",",""))
        return y if y.is_finite() else None
    except InvalidOperation:
        return None

def period(receipt):
    a,b=(receipt.get(k) for k in ("start","end"))
    if not isinstance(a,str) or not isinstance(b,str):
        raise ValueError("PERIOD_TYPE")
    a,b=(_parse_official_event_date(x,market="receipt",kind="period",symbol="") for x in (a,b))
    if not date(2021,1,1)<=a<=b<=date(2026,12,31) or (b-a).days>366:
        raise ValueError("PERIOD_RANGE")
    return a,b

def economics(row):
    return tuple(number(choose(row,aliases)) for aliases in (CASH,PREV,REF,BONUS,RIGHTS))

def collect(root,*,on_period=None,on_action_row=None):
    root=Path(root)
    if not root.is_dir() or _is_reparse(root):
        raise ValueError("ROOT")
    candidates=defaultdict(set)
    summaries={}
    windows=defaultdict(set)
    n=total=0
    for folder,m in FOLDERS.items():
        c=Counter()
        summaries[m]=c
        directory=root/folder
        if not directory.is_dir() or _is_reparse(directory):
            continue
        payloads={}
        receipts=[]
        for p in sorted(directory.iterdir()):
            if p.suffix.lower()!=".json":
                continue
            n+=1
            if n>250:
                raise ValueError("FILE_LIMIT")
            try:
                if not p.is_file() or _is_reparse(p) or p.stat().st_size>MAX_FILE:
                    raise ValueError("FILE")
                raw=p.read_bytes()
                total+=len(raw)
                if len(raw)>MAX_FILE or total>MAX_TOTAL:
                    raise RuntimeError("BYTE_LIMIT")
                obj=json.loads(raw.decode("utf-8-sig"),parse_constant=lambda _: (_ for _ in ()).throw(ValueError("NONFINITE")))
                if not isinstance(obj,dict):
                    raise ValueError("OBJECT")
                if "response_sha256" in obj:
                    receipts.append(obj)
                else:
                    payloads[hashlib.sha256(raw).hexdigest()]=obj
            except (ValueError,OSError,TypeError):
                c["file_blocked"]+=1
        for receipt in receipts:
            c["receipt_records"]+=1
            h=receipt.get("response_sha256")
            origin=source_of(receipt,m)
            if not isinstance(h,str) or h.lower() not in payloads or origin is None:
                c["receipt_hash_or_source_blocked"]+=1
                continue
            c["hash_and_source_matched_receipts"]+=1
            try:
                a,b=period(receipt)
            except (ValueError,TypeError):
                c["receipt_period_blocked"]+=1
                continue
            c["valid_requested_period_receipts"]+=1
            _,kind=origin
            windows[(m,kind)].add((a,b))
            obj=payloads[h.lower()]
            try:
                rows=tables(obj,kind)
            except (ValueError,TypeError):
                c["no_parseable_event_table"]+=1
                if on_period is not None:
                    on_period(m,kind,a,b,"no_parseable_table")
                continue
            c["parsed_receipts"]+=1
            staged=[]
            action_rows=[]
            outside=0
            try:
                for r in rows:
                    sym=str(choose(r,CODES) or "").strip()
                    if not re.fullmatch(r"[1-9][0-9]{3}",sym):
                        continue
                    d=_parse_official_event_date(choose(r,EX_DATES if kind=="ex" else RED_DATES),market=m,kind=kind,symbol=sym)
                    if not a<=d<=b:
                        outside+=1
                        continue
                    e=event(r,m,kind)
                    if e is not None and on_action_row is not None:
                        action_rows.append((e[0],r))
                    if e is not None and e[0][3]=="CASH_DIVIDEND_CANDIDATE":
                        staged.append((e[0],economics(r)))
            except (ValueError,TypeError,ArithmeticError):
                c["parsed_receipt_row_blocked"]+=1
                if on_period is not None:
                    on_period(m,kind,a,b,"row_blocked")
                continue
            if on_period is not None:
                on_period(m,kind,a,b,"parsed_with_outside_rows" if outside else "parsed_in_period")
            if on_action_row is not None and not outside and obj.get("stat")==("OK" if m=="twse" else "ok"):
                for identity,row in action_rows:
                    on_action_row(identity,row)
            c["four_digit_outside_requested_rows"]+=outside
            c["receipts_with_outside_rows"]+=int(outside>0)
            c["cash_candidate_occurrences_in_requested_period"]+=len(staged)
            for identity,value in staged:
                candidates[identity].add(value)
    return candidates,{"receipt_diagnostics":summaries,
        "distinct_requested_windows":[{"market":m,"kind":k,"windows":len(v),
          "first_requested_start":min(a for a,b in v).isoformat(),
          "last_requested_end":max(b for a,b in v).isoformat()} for (m,k),v in sorted(windows.items())],
        "bytes_examined":total}

def reconcile(candidates,calendar,read_prices,*,on_witnesses=None):
    index={d:i for i,d in enumerate(calendar)}
    if calendar!=sorted(set(calendar)):
        raise ValueError("CALENDAR")
    required=set()
    for m,s,d,t in candidates:
        i=index.get(d)
        if i is not None and i>0:
            required.update(((m,s,d),(m,s,calendar[i-1])))
    observed={}
    def accept(row):
        m,s,d,sig=row
        k=(m,s,d)
        if k in required:
            observed[k]=Decimal(sig.split(",")[3])/10000
    footer=read_prices(accept)
    counters={m:Counter({k:0 for k in (
        "amount_conflict","no_explicit_positive_cash","incomplete_reference_prices",
        "bonus_or_subscription_not_explicit_zero","reference_cash_arithmetic_differs",
        "no_prior_or_event_bar","prior_close_differs","strict_cash_arithmetic_witness")}) for m in BASELINE}
    witnesses=[]
    for identity,values in sorted(candidates.items()):
        m,s,d,_=identity
        c=counters[m]
        if len(values)!=1:
            bucket="amount_conflict"
        else:
            cash,prev,ref,bonus,rights=next(iter(values))
            i=index.get(d)
            if cash is None or cash<=0:
                bucket="no_explicit_positive_cash"
            elif prev is None or ref is None or min(prev,ref)<=0:
                bucket="incomplete_reference_prices"
            elif bonus!=0 or rights!=0:
                bucket="bonus_or_subscription_not_explicit_zero"
            elif prev-ref!=cash:
                bucket="reference_cash_arithmetic_differs"
            elif i is None or i==0 or (m,s,d) not in observed or (m,s,calendar[i-1]) not in observed:
                bucket="no_prior_or_event_bar"
            elif observed[(m,s,calendar[i-1])]!=prev:
                bucket="prior_close_differs"
            else:
                bucket="strict_cash_arithmetic_witness"
                witnesses.append([m,s,d,format(cash,"f"),format(prev,"f"),format(ref,"f")])
        c[bucket]+=1
    if sum(sum(c.values()) for c in counters.values())!=len(candidates):
        raise ValueError("CANDIDATE_CONSERVATION")
    if on_witnesses is not None:
        on_witnesses(tuple(tuple(w) for w in witnesses))
    return {"cash_candidate_identities":len(candidates),"markets":counters,
            "strict_cash_witness_sha256":hashlib.sha256(enc(witnesses)).hexdigest(),
            "price_footer":footer,"cash_reference_arithmetic_is_not_entitlement":True,
            "strict_exact_equality_no_rounding_tolerance":True,
            "no_explicit_cash_inference_from_reference_difference":True}

def run(root,calendar,key):
    identities=[]
    audit(root,on_events=identities.extend)
    if hashlib.sha256(enc(sorted(identities))).hexdigest()!=EVENT_HASH:
        raise ValueError("PINNED_EVENT_IDENTITY")
    candidates,receipts=collect(root)
    if not set(candidates)<=set(identities):
        raise ValueError("UNEXPECTED_EVENT_IDENTITY")
    result=reconcile(candidates,calendar,lambda cb:verify(root/NAME,key,calendar,BASELINE,on_row=cb))
    if result["price_footer"]["rows_sha256"]!=SNAPSHOT_HASH:
        raise ValueError("PINNED_PRICE_DIGEST")
    return {"status":"CASH_ACTION_EVIDENCE_DIAGNOSTIC_COMPLETE",**receipts,**result,
        "event_identity_sha256":EVENT_HASH,"reference_sha256":EXPECTED_HASH,
        "requested_windows_not_proof_of_coverage":True,
        "original_issuer_announcements_verified":False,"cash_entitlement_verified":False,
        "corporate_action_coverage_verified":False,"approved_training_rows":0,
        "approved_total_return_rows":0,"production_neon_writes":0,
        "line_messages_sent":0,"http_requests":0,"model_release":"BLOCKED"}

if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--root",type=Path,required=True)
    p.add_argument("--calendar-supplement",type=Path,required=True)
    p.add_argument("--vault",type=Path,required=True)
    a=p.parse_args()
    from scripts.twse_archive_key_vault import load_archive_key_hex
    calendar=load_frozen_calendar(a.root,a.calendar_supplement)
    key=load_archive_key_hex(a.vault)
    try:
        print(json.dumps(run(a.root,calendar,key),indent=2,allow_nan=False))
    finally:
        del key
