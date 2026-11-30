"""Hash-linked raw exchange action cache diagnostics. No economic label approval."""
import argparse
from collections import Counter,defaultdict
from datetime import date
from hashlib import sha256
import json
from pathlib import Path
import re

from scripts.v51_action_cache_inventory import START,END
from scripts.v51_archive_reconcile import _is_reparse,EXCLUDED
from scripts.official_dividend_monthly_preview import _parse_official_event_date
from scripts.twse_official_research_action_reconcile import EXACT_SOURCES

FOLDERS={"official-action-cache":"twse","official-tpex-action-cache":"tpex",
         "official-tpex-delayed-exit-cache":"tpex","v53-corporate-action-cache":None}
SOURCES={url:(m,k) for (m,k),urls in EXACT_SOURCES.items() for url in urls}
SOURCES.update({"TWSE_TWT49U":("twse","ex"),"TWSE_TWTAUU":("twse","reduction"),
                "TPEx_exDailyQ":("tpex","ex"),"TPEx_revivt":("tpex","reduction")})
CODES=("股票代號","證券代號","代號","Code","SecuritiesCompanyCode","股票代碼")
EX_DATES=("除權息日期","除權日期","資料日期","日期","Date")
RED_DATES=("恢復買賣日期","恢復交易日期","日期","Resume Date")
TYPES=("權/息","權或息","權息別","類別","除權息")
CASH=("現金股利","每股現金股利","每股配發現金股利")
SHARES=("每仟股換發股數","每千股換發股數","原股票每千股換發新股票","每仟股無償配股")
MAX_FILE=32_000_000
MAX_TOTAL=250_000_000

def norm(x):
    return re.sub(r"\s+","",x).replace("\ufeff","") if isinstance(x,str) else ""

def choose(row,aliases):
    values=[v for k,v in row.items() if norm(k) in aliases]
    if not values:
        return None
    if len({str(x) for x in values})!=1:
        raise ValueError("AMBIGUOUS_FIELD")
    return values[0]

def tables(obj,kind):
    if not isinstance(obj,dict):
        raise ValueError("PAYLOAD_SCHEMA")
    candidates=obj.get("tables") if "tables" in obj else [obj]
    if not isinstance(candidates,list) or len(candidates)>20:
        raise ValueError("TABLE_COUNT")
    matches=[]
    for t in candidates:
        if not isinstance(t,dict):
            continue
        fields=t.get("fields")
        rows=t.get("data")
        if not isinstance(fields,list) or not isinstance(rows,list):
            continue
        names=[norm(x) for x in fields]
        if not set(names).intersection(CODES) or not set(names).intersection(EX_DATES if kind=="ex" else RED_DATES):
            continue
        if any(not x for x in names) or len(set(names))!=len(names) or len(rows)>8000:
            raise ValueError("TABLE_SCHEMA")
        if any(not isinstance(r,list) or len(r)!=len(names) for r in rows):
            raise ValueError("ROW_WIDTH")
        matches.append([dict(zip(names,r)) for r in rows])
    if len(matches)!=1:
        raise ValueError("NO_UNIQUE_EVENT_TABLE")
    return matches[0]

def source_of(obj,market):
    origins={SOURCES[v] for k in ("source","source_url") if isinstance((v:=obj.get(k)),str) and v in SOURCES}
    if len(origins)!=1:
        return None
    m,k=next(iter(origins))
    if market is not None and m!=market or obj.get("market",m)!=m or obj.get("kind",k)!=k:
        return None
    return m,k

def event(row,m,k):
    s=str(choose(row,CODES) or "").strip()
    if not re.fullmatch(r"[1-9][0-9]{3}",s) or s in EXCLUDED:
        return None
    d=_parse_official_event_date(choose(row,EX_DATES if k=="ex" else RED_DATES),market=m,kind=k,symbol=s)
    if not START<=d<=END:
        return None
    raw_kind=str(choose(row,TYPES) or "")
    typ=("CAPITAL_REDUCTION" if k=="reduction" else "CASH_DIVIDEND_CANDIDATE" if "息" in raw_kind and "權" not in raw_kind
         else "RIGHTS_CANDIDATE" if "權" in raw_kind and "息" not in raw_kind else "MIXED_OR_UNKNOWN")
    # Do not equate ex-reference price difference, blank fields, or stock rights to cash payout.
    return (m,s,d.isoformat(),typ),choose(row,CASH),choose(row,SHARES)

def audit(root,*,on_events=None):
    root=Path(root)
    if not root.is_dir() or _is_reparse(root):
        raise ValueError("ROOT")
    events=defaultdict(set)
    stats={}
    schema=defaultdict(Counter)
    fields_seen=defaultdict(Counter)
    source_pairs=Counter()
    source_dates=defaultdict(set)
    total=0
    file_count=0
    for name,market in FOLDERS.items():
        c=Counter()
        stats[name]=c
        folder=root/name
        if not folder.is_dir() or _is_reparse(folder):
            continue
        payloads={}
        receipts=defaultdict(list)
        for p in sorted(folder.iterdir()):
            if p.suffix.lower()!=".json":
                continue
            file_count+=1
            if file_count>500:
                raise ValueError("FILE_COUNT_LIMIT")
            c["files_seen"]+=1
            try:
                if not p.is_file() or _is_reparse(p) or p.stat().st_size>MAX_FILE:
                    raise ValueError("FILE_LIMIT")
                raw=p.read_bytes()
                total+=len(raw)
                if len(raw)>MAX_FILE or total>MAX_TOTAL:
                    raise RuntimeError("BYTE_LIMIT")
                obj=json.loads(raw.decode("utf-8-sig"),parse_constant=lambda _: (_ for _ in ()).throw(ValueError("NONFINITE")))
                if not isinstance(obj,dict):
                    continue
                h=obj.get("response_sha256")
                if isinstance(h,str) and re.fullmatch(r"[0-9a-fA-F]{64}",h):
                    c["receipt_records"]+=1
                    schema[name][",".join(sorted(obj.keys()))]+=1
                    origin=source_of(obj,market)
                    receipts[h.lower()].append(origin)
                    c["recognized_receipt_source"]+=int(origin is not None)
                else:
                    payloads[sha256(raw).hexdigest()]=obj
            except (ValueError,TypeError,OSError,ArithmeticError):
                c["file_blocked"]+=1
        for h,origins in receipts.items():
            if h not in payloads:
                c["receipt_without_raw_match"]+=1
                continue
            c["hash_matched_raw_payloads"]+=1
            if None in origins or len(set(origins))!=1:
                c["source_unrecognized_or_conflicting"]+=1
                continue
            m,k=origins[0]
            obj=payloads[h]
            source_pairs[(m,k)]+=1
            for t in obj.get("tables",[obj]) if isinstance(obj.get("tables",[obj]),list) else []:
                if isinstance(t,dict) and isinstance(t.get("fields"),list):
                    fields_seen[name][",".join(norm(x) for x in t["fields"])]+=1
            try:
                rows=tables(obj,k)
                staged=[]
                for row in rows:
                    e=event(row,m,k)
                    if e is not None:
                        staged.append(e)
                c["parsed_event_tables"]+=1
                c["source_rows_examined"]+=len(rows)
                for identity,cash,shares in staged:
                    # Preserve ambiguity as a diagnostic; do not convert amounts to numbers.
                    events[identity].add((str(cash) if cash is not None else None,str(shares) if shares is not None else None))
                    source_dates[(m,k)].add(identity[2])
                    c["candidate_occurrences"]+=1
            except (ValueError,TypeError,KeyError,ArithmeticError):
                c["matched_payload_not_parsed"]+=1
    if on_events is not None:
        on_events(tuple(sorted(events)))
    by_type=Counter((m,t) for m,s,d,t in events)
    return {"status":"ACTION_RECEIPT_REVIEW_COMPLETE","folders":stats,"bytes_examined":total,
            "receipt_key_shapes":{k:dict(v) for k,v in schema.items()},
            "matched_table_field_shapes":{k:dict(v) for k,v in fields_seen.items()},
            "matched_sources":[{"market":m,"kind":k,"payloads":n,"observed_event_dates":len(source_dates[(m,k)]),
                "first_event":min(source_dates[(m,k)],default=None),"last_event":max(source_dates[(m,k)],default=None)}
                for (m,k),n in sorted(source_pairs.items())],
            "candidate_typed_identities":len(events),
            "candidate_market_issuer_dates":len({(m,s,d) for m,s,d,t in events}),
            "candidate_issuers":len({(m,s) for m,s,d,t in events}),
            "candidate_types":[{"market":m,"type":t,"count":n} for (m,t),n in sorted(by_type.items())],
            "candidate_amount_field_disagreements":sum(len(v)>1 for v in events.values()),
            "candidate_identities_with_cash_field":sum(any(c not in (None,"","--","-") for c,_ in v) for v in events.values()),
            "candidate_identities_with_share_field":sum(any(s not in (None,"","--","-") for _,s in v) for v in events.values()),
            "requested_periods_not_verified":True,"amount_units_and_entitlement_not_verified":True,
            "source_origin_authenticated":False,"corporate_action_coverage_verified":False,
            "approved_total_return_rows":0,"approved_training_rows":0,"production_neon_writes":0,
            "line_messages_sent":0,"http_requests":0,"model_release":"BLOCKED"}

if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--root",required=True,type=Path)
    print(json.dumps(audit(p.parse_args().root),indent=2,ensure_ascii=True,allow_nan=False))
