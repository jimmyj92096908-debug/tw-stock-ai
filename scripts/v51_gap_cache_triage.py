"""Compare observed-span gap keys with existing official bulk quote caches.

Research candidates only; absent or unpriced rows never prove suspension.
TPEx dated endpoint date anchoring is unresolved. No network, no writes.
"""
from collections import Counter
from datetime import date
from decimal import Decimal
import hashlib
import json
from pathlib import Path
import re

from scripts.v51_calendar_reference_audit import read_file
from scripts.v51_archive_reconcile import _is_reparse, _valid_bar, _scaled_exact
from src.official_market_feed import _parse_twse
from src.tpex_dated_bulk_canary import parse_day

def classify(gaps, root, parser=None):
    if sum(len(codes) for codes in gaps.values())>100_000:
        raise ValueError("GAP_LIMIT")
    counter_fields=("gap_keys","no_complete_cache_pair","valid_candidate_in_cache",
                    "no_valid_candidate_in_parsed_cache","cache_pair_blocked","cache_pairs_parsed")
    counts={m:Counter({k:0 for k in counter_fields}) for m in ("twse","tpex")}
    by_year={m:Counter() for m in counts}
    pending={m:Counter() for m in counts}
    for (m,d),codes in sorted(gaps.items()):
        if m not in counts or not codes or any(not re.fullmatch(r"[1-9][0-9]{3}",s) for s in codes):
            raise ValueError("GAP_IDENTITY")
        day=date.fromisoformat(d)
        c=counts[m]
        n=len(codes)
        c["gap_keys"]+=n
        by_year[m][d[:4]]+=n
        folder=Path(root)/f"official-{m}-bulk-price-cache"
        p=folder/f"{d}.response.json"
        q=folder/f"{d}.receipt.json"
        if not folder.is_dir() or _is_reparse(folder) or not p.exists() or not q.exists():
            c["no_complete_cache_pair"]+=n
            pending[m][d]+=n
            continue
        try:
            raw=read_file(p)
            receipt=json.loads(read_file(q).decode("utf-8-sig"))
            hashes={str(receipt[k]).lower() for k in ("sha256","response_sha256","raw_sha256")
                    if k in receipt and re.fullmatch(r"[0-9a-fA-F]{64}",str(receipt[k]))}
            if hashes!={hashlib.sha256(raw).hexdigest()}:
                raise ValueError("HASH_MISMATCH")
            payload=json.loads(raw.decode("utf-8-sig"))
            bars=(parser(m,payload,day) if parser is not None else
                  _parse_twse(payload,day) if m=="twse" else parse_day(payload,day,include_bars=True)["bars"])
            seen=set()
            usable=set()
            for r in bars:
                s=r.get("stock_id")
                if r.get("market")!=m or r.get("trade_date")!=day or not isinstance(s,str) or s in seen:
                    raise ValueError("BAR_IDENTITY_OR_DUPLICATE")
                seen.add(s)
                if s in codes and _valid_bar(r) and _scaled_exact(r) and r["volume"]<=2**53-1:
                    usable.add(s)
            c["cache_pairs_parsed"]+=1
            c["valid_candidate_in_cache"]+=len(usable)
            c["no_valid_candidate_in_parsed_cache"]+=n-len(usable)
            if n>len(usable):
                pending[m][d]+=n-len(usable)
        except (ValueError,TypeError,OSError,AttributeError,KeyError,ArithmeticError):
            c["cache_pair_blocked"]+=n
            pending[m][d]+=n
    for m,c in counts.items():
        if c["gap_keys"]!=sum(c[k] for k in ("no_complete_cache_pair","valid_candidate_in_cache","no_valid_candidate_in_parsed_cache","cache_pair_blocked")):
            raise ValueError("GAP_CONSERVATION")
    return {"status":"GAP_CACHE_TRIAGE_COMPLETE","markets":{
        m:{"counts":dict(c),"gap_keys_by_year":dict(sorted(by_year[m].items())),
           "gap_dates":sum(1 for market,_ in gaps if market==m),
           "unresolved_after_cache_candidate_search":sum(pending[m].values()),
           "priority_dates_by_unresolved_keys":[{"date":d,"keys":n} for d,n in sorted(pending[m].items(),key=lambda p:(-p[1],p[0]))[:15]]}
        for m,c in counts.items()},
        "scope":"INTERNAL_AND_TRAILING_GAPS_ONLY",
        "no_valid_candidate_does_not_prove_suspension":True,"candidate_date_independently_verified_tpex":False,
        "listing_intervals_verified":False,"approved_new_rows":0,"approved_training_rows":0,
        "http_requests":0,"production_neon_writes":0,"line_messages_sent":0,"model_release":"BLOCKED"}
