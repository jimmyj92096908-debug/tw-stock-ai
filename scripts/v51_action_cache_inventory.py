"""Bounded offline inventory of existing corporate-action research evidence.

Only the existing exact monthly preview schema is admitted as candidate events.
Other formats receive schema diagnostics, not inferred market/date or economics.
"""
import argparse
from collections import Counter,defaultdict
from datetime import date,timedelta
import hashlib
import json
from pathlib import Path
import re
from scripts.v51_archive_reconcile import _is_reparse,EXCLUDED
from scripts.twse_official_research_action_reconcile import inspect_month,require_date

FOLDERS=("official-action-cache","official-tpex-action-cache",
         "v53-corporate-action-cache","official-tpex-delayed-exit-cache")
SCOPE="TWSE_TPEX_CURRENT_OFFICIAL_EXRIGHT_MONTHLY_EVIDENCE_NOT_TOTAL_RETURN"
START=date(2021,11,23)
END=date(2026,11,27)
MAX_FILES=600
MAX_BYTES=32_000_000
MAX_TOTAL=400_000_000
KEYS=("scope","schema_version","status","stat","fields","data","tables","aaData",
      "records","raw_base64","response_sha256","raw_sha256","sha256","source_url",
      "source","market","kind","query_from","query_to","requested_start",
      "requested_end","source_evidence","candidates","events","source_reports",
      "private_events","private_candidate_events","summary","payload","response")

def discover(root):
    root=Path(root)
    if not root.is_dir() or _is_reparse(root):
        raise ValueError("PRIVATE_ROOT")
    found=[]
    for folder in (root,*(root/x for x in FOLDERS)):
        if not folder.is_dir() or _is_reparse(folder):
            continue
        for p in folder.iterdir():
            if p.suffix.lower()!=".json":
                continue
            if folder==root and not re.search(r"action|dividend|exright|ex-right|exref",p.name,re.I):
                continue
            found.append((folder.name if folder!=root else "root",p))
            if len(found)>MAX_FILES:
                raise ValueError("FILE_COUNT_LIMIT")
    return sorted(found,key=lambda x:(x[0],x[1].name))

def audit(root):
    files=discover(root)
    stats=defaultdict(Counter)
    shapes=defaultdict(Counter)
    periods=set()
    events=set()
    source_hashes=set()
    amounts=Counter()
    types=Counter()
    total=0
    for folder,p in files:
        c=stats[folder]
        c["files_seen"]+=1
        try:
            if not p.is_file() or _is_reparse(p) or p.stat().st_size>MAX_BYTES:
                c["unsafe_or_oversize"]+=1
                continue
            total+=p.stat().st_size
            if total>MAX_TOTAL:
                raise RuntimeError("TOTAL_BYTES_LIMIT")
            raw=p.read_bytes()
            if len(raw)>MAX_BYTES:
                raise ValueError("FILE_SIZE")
            obj=json.loads(raw.decode("utf-8-sig"),parse_constant=lambda _: (_ for _ in ()).throw(ValueError("NONFINITE_JSON")))
            c["readable_json"]+=1
            if isinstance(obj,dict):
                shape=",".join(k for k in KEYS if k in obj) or "(other object)"
            else:
                shape=type(obj).__name__
            shapes[folder][shape]+=1
            if not isinstance(obj,dict) or obj.get("scope")!=SCOPE:
                c["other_schema_not_admitted"]+=1
                continue
            a,b=require_date(obj.get("query_from")),require_date(obj.get("query_to"))
            if a>b or (b-a).days>30:
                raise ValueError("PREVIEW_PERIOD")
            candidates,_=inspect_month(obj,a,b)
            # Entire preview must validate before any candidates enter the inventory.
            c["structurally_valid_monthly_previews"]+=1
            periods.add((a,b))
            source_hashes.add(hashlib.sha256(raw).hexdigest())
            for e in candidates:
                m,s,d=e["market"],e["stock_id"],e["ex_date"]
                if not re.fullmatch(r"[1-9][0-9]{3}",s) or s in EXCLUDED or not START<=date.fromisoformat(d)<=END:
                    c["out_of_scope_candidate_occurrences"]+=1
                    continue
                k=(m,s,d,e["action_type_candidate"],
                   e.get("reference_price_factor_if_available"),
                   e.get("explicit_cash_dividend_per_share"),
                   e.get("share_exchange_per_thousand_if_available"))
                if k in events:
                    c["duplicate_candidate_occurrences"]+=1
                    continue
                events.add(k)
                types[(m,k[3])]+=1
                amounts["explicit_cash_present"]+=int(k[5] is not None)
                amounts["share_exchange_present"]+=int(k[6] is not None)
        except (ValueError,TypeError,KeyError,AttributeError,OSError,ArithmeticError):
            c["blocked_file_or_preview"]+=1
    days=set()
    for a,b in periods:
        a,b=max(a,START),min(b,END)
        while a<=b:
            days.add(a)
            a+=timedelta(days=1)
    identity={(m,s,d) for m,s,d,*_ in events}
    return {"status":"ACTION_CACHE_INVENTORY_COMPLETE","files_seen":len(files),
            "bounded_bytes_examined":total,"folders":{k:dict(v) for k,v in stats.items()},
            "recognized_schema_shapes":{k:dict(v) for k,v in shapes.items()},
            "structural_preview_periods":len(periods),
            "distinct_preview_file_hashes":len(source_hashes),
            "calendar_days_in_structural_preview_periods":len(days),
            "structural_preview_days_by_year":dict(sorted(Counter(str(d.year) for d in days).items())),
            "candidate_economic_events":len(events),"candidate_market_issuer_dates":len(identity),
            "candidate_issuers":len({(m,s) for m,s,d in identity}),
            "candidate_types":[{"market":m,"type":t,"count":n} for (m,t),n in sorted(types.items())],
            "candidate_amount_availability":dict(amounts),
            "structural_period_does_not_prove_complete_feed":True,
            "candidates_not_joined_to_frozen_feature_cohort":True,
            "source_origin_authenticated":False,"corporate_action_coverage_verified":False,
            "historical_announcement_vintage_verified":False,"approved_total_return_rows":0,
            "approved_training_rows":0,"production_neon_writes":0,"line_messages_sent":0,
            "http_requests":0,"model_release":"BLOCKED"}

if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--root",required=True,type=Path)
    print(json.dumps(audit(p.parse_args().root),indent=2,allow_nan=False))
