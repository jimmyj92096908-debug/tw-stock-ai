"""Offline TWSE STOCK_DAY cache gap review. No price imputation or approval."""
from collections import Counter, defaultdict
from datetime import date
import hashlib
import json
from pathlib import Path
import re
from scripts.v51_archive_reconcile import _is_reparse, _valid_bar, _scaled_exact
from scripts.v51_calendar_reference_audit import read_file
from src.official_market_feed import numeric, nonnegative_int, official_date

FIELDS=("日期","開盤價","最高價","最低價","收盤價","成交股數")

def parse_monthly(obj):
    if not isinstance(obj,dict) or obj.get("stat")!="OK":
        raise ValueError("MONTH_STATUS")
    fields=obj.get("fields")
    rows=obj.get("data")
    title=obj.get("title")
    if (not isinstance(fields,list) or any(fields.count(k)!=1 for k in FIELDS)
        or not isinstance(title,str) or len(title)>250 or not isinstance(rows,list) or not 1<=len(rows)<=31):
        raise ValueError("MONTH_SCHEMA")
    title=re.sub(r"[0-9]{2,4}年","",title)
    codes=re.findall(r"(?<![0-9])[1-9][0-9]{3}(?![0-9])",title)
    if len(codes)!=1:
        raise ValueError("MONTH_ISSUER")
    code=codes[0]
    idx={k:fields.index(k) for k in FIELDS}
    result={}
    months=set()
    for r in rows:
        if not isinstance(r,list) or len(r)!=len(fields):
            raise ValueError("MONTH_ROW")
        d=official_date(r[idx["日期"]]).isoformat()
        if d in result:
            raise ValueError("MONTH_DUPLICATE")
        months.add(d[:7])
        try:
            bar={k:numeric(r[idx[f]]) for k,f in zip(("open","high","low","close"),FIELDS[1:5])}
            bar["volume"]=nonnegative_int(r[idx["成交股數"]])
            valid=_valid_bar(bar) and _scaled_exact(bar) and bar["volume"]<=2**53-1
            result[d]=tuple(int(bar[k]*10000) for k in ("open","high","low","close"))+(bar["volume"],) if valid else None
        except (ValueError,TypeError,ArithmeticError):
            result[d]=None
    if len(months)!=1:
        raise ValueError("MONTH_MIXED")
    return code,next(iter(months)),result

def review(gaps,root,*,on_target=None,on_sources=None):
    targets=defaultdict(set)
    for (m,d),codes in gaps.items():
        if m=="twse":
            for s in codes:
                targets[(s,d[:7])].add(d)
    folder=Path(root)/"official-stock-day-cache"
    counts=Counter()
    receipts=set()
    payloads=[]
    if folder.is_dir() and not _is_reparse(folder):
        paths=[]
        for p in folder.iterdir():
            if p.suffix.lower()==".json":
                paths.append(p)
                if len(paths)>1000:
                    raise ValueError("MONTH_CACHE_FILE_LIMIT")
        for p in sorted(paths):
            try:
                raw=read_file(p)
                obj=json.loads(raw.decode("utf-8-sig"))
                if not isinstance(obj,dict):
                    raise ValueError("CACHE_OBJECT")
                hashes={str(obj[k]).lower() for k in ("sha256","response_sha256","raw_sha256")
                        if k in obj and re.fullmatch(r"[0-9a-fA-F]{64}",str(obj[k]))}
                if len(hashes)==1:
                    receipts.update(hashes)
                    counts["receipt_hash_records"]+=1
                if "fields" in obj and "data" in obj:
                    counts["table_payloads_seen"]+=1
                    try:
                        s,m,rows=parse_monthly(obj)
                        if (s,m) in targets:
                            payloads.append((s,m,rows,hashlib.sha256(raw).hexdigest()))
                    except (ValueError,TypeError,ArithmeticError):
                        counts["unrecognized_monthly_tables"]+=1
                counts["json_readable"]+=1
            except (ValueError,TypeError,OSError,ArithmeticError):
                counts["cache_file_blocked"]+=1
    evidence=defaultdict(list)
    for s,m,rows,h in payloads:
        if h in receipts:
            evidence[(s,m)].append((rows,h))
            counts["target_month_payloads_receipt_matched"]+=1
        else:
            counts["target_month_payloads_without_receipt"]+=1
    outcomes=Counter({k:0 for k in ("valid_candidate","conflicting_candidate","unpriced_or_invalid_row","no_row_in_matched_month","no_matched_month")})
    pending=[]
    for (s,m),days in sorted(targets.items()):
        sources=evidence[(s,m)]
        remaining=0
        local={}
        for d in sorted(days):
            values={rows[d] for rows,_ in sources if d in rows}
            if not sources:
                bucket="no_matched_month"
            elif not values:
                bucket="no_row_in_matched_month"
            elif len(values)>1:
                bucket="conflicting_candidate"
            elif values=={None}:
                bucket="unpriced_or_invalid_row"
            else:
                bucket="valid_candidate"
            outcomes[bucket]+=1
            local[d]=bucket
            remaining+=int(bucket!="valid_candidate")
        if on_target is not None:
            on_target(s,m,dict(local),len(sources))
        if on_sources is not None:
            on_sources(s,m,dict(local),sorted(h for _,h in sources))
        if remaining:
            pending.append(remaining)
    if sum(outcomes.values())!=sum(map(len,targets.values())):
        raise ValueError("MONTH_GAP_CONSERVATION")
    return {"status":"TWSE_MONTHLY_CACHE_DIAGNOSTIC_COMPLETE","cache_counts":dict(counts),
        "twse_gap_keys":sum(outcomes.values()),"twse_target_issuer_months":len(targets),
        "twse_matched_issuer_months":sum(bool(evidence[k]) for k in targets),
        "twse_gap_outcomes":dict(outcomes),"twse_issuer_months_still_unresolved":len(pending),
        "tpex_gap_keys_not_examined_by_monthly_parser":sum(len(v) for (m,d),v in gaps.items() if m=="tpex"),
        "receipt_matching_by_content_hash_only":True,"receipt_origin_authenticated":False,
        "absence_proves_halt":False,"approved_new_rows":0,"approved_training_rows":0,
        "http_requests":0,"production_neon_writes":0,"line_messages_sent":0,"model_release":"BLOCKED"}
