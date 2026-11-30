"""Issuer depth against frozen TWSE reference, not listing/eligibility proof."""
import hashlib
import json
from pathlib import Path
from collections import Counter
from itertools import groupby

EXPECTED_HASH="9c90a164655c781757bc1c14741c66f09b512b6308df502dc83aa876bf909ba1"
EXPECTED_DAYS=1216
THRESHOLDS=(60,120,240,1000)

def load_frozen_calendar(root,supplement):
    from scripts.v51_calendar_reference_audit import months,read_file,parse_month,START,END
    from scripts.v51_archive_reconcile import _is_reparse
    base=Path(root)/"official-market-calendar-cache"
    extra=Path(supplement)
    if any(not p.is_dir() or _is_reparse(p) for p in (base,extra)):
        raise ValueError("CALENDAR_DIRECTORY_UNAVAILABLE")
    dates=set()
    for month in months():
        def pair(folder):
            p=folder/f"twse-fmtqik-{month}.response.json"
            q=folder/f"twse-fmtqik-{month}.receipt.json"
            if not p.exists() and not q.exists():
                return None
            return parse_month(read_file(p),json.loads(read_file(q).decode("utf-8-sig")),month)
        old=pair(base)
        new=pair(extra)
        if old is not None and new is not None and not old<=new:
            raise ValueError("SUPPLEMENT_LOSES_PRIOR_DATES")
        selected=new if new is not None else old
        if selected is None:
            raise ValueError("MISSING_CALENDAR_MONTH")
        dates.update(d.isoformat() for d in selected if START<=d<=END)
    result=sorted(dates)
    if len(result)!=EXPECTED_DAYS or hashlib.sha256(json.dumps(result,separators=(",",":")).encode()).hexdigest()!=EXPECTED_HASH:
        raise ValueError("FROZEN_CALENDAR_MISMATCH")
    return result

def summarize_depth(rows,calendar,roster,gap_keys=None):
    if not calendar or len(calendar)>3000 or list(calendar)!=sorted(set(calendar)):
        raise ValueError("INVALID_REFERENCE")
    index={d:i for i,d in enumerate(calendar)}
    result={}
    for market in ("twse","tpex"):
        result[market]={"selected_issuers":len(roster[market]),"issuers_with_observations":0,
            "observed_rows_on_reference":0,"rows_outside_reference":0,
            "before_first_observed_slots":0,"after_last_observed_slots":0,
            "internal_unobserved_slots":0,"issuers_with_internal_gaps":0,
            "issuers_observed_on_last_reference_day":0,"issuers_covering_all_reference_days":0,
            "at_least_observed_sessions":{str(x):0 for x in THRESHOLDS},
            "at_least_consecutive_sessions_anywhere":{str(x):0 for x in THRESHOLDS},
            "at_least_consecutive_sessions_ending_reference_last_day":{str(x):0 for x in THRESHOLDS}}
    seen=set()
    for (market,code),group in groupby(rows,key=lambda r:(r[0],r[1])):
        if market not in result or code not in roster[market] or (market,code) in seen:
            raise ValueError("ROW_IDENTITY_OR_ORDER")
        seen.add((market,code))
        r=result[market]
        seq=[]
        prev=None
        for _,_,d in group:
            if prev is not None and d<=prev:
                raise ValueError("DUPLICATE_OR_UNSORTED_DATE")
            prev=d
            if d not in index:
                r["rows_outside_reference"]+=1
                continue
            seq.append(index[d])
        if not seq:
            continue
        r["issuers_with_observations"]+=1
        n=len(seq)
        gaps=seq[-1]-seq[0]+1-n
        r["observed_rows_on_reference"]+=n
        r["before_first_observed_slots"]+=seq[0]
        r["after_last_observed_slots"]+=len(calendar)-1-seq[-1]
        if gap_keys is not None:
            for a,b in zip(seq,seq[1:]):
                for i in range(a+1,b):
                    gap_keys.setdefault((market,calendar[i]),set()).add(code)
            for i in range(seq[-1]+1,len(calendar)):
                gap_keys.setdefault((market,calendar[i]),set()).add(code)
        r["internal_unobserved_slots"]+=gaps
        r["issuers_with_internal_gaps"]+=int(gaps>0)
        r["issuers_observed_on_last_reference_day"]+=int(seq[-1]==len(calendar)-1)
        r["issuers_covering_all_reference_days"]+=int(n==len(calendar))
        longest=run=1
        for a,b in zip(seq,seq[1:]):
            run=run+1 if b==a+1 else 1
            longest=max(longest,run)
        latest=run if seq[-1]==len(calendar)-1 else 0
        for x in THRESHOLDS:
            r["at_least_observed_sessions"][str(x)]+=int(n>=x)
            r["at_least_consecutive_sessions_anywhere"][str(x)]+=int(longest>=x)
            r["at_least_consecutive_sessions_ending_reference_last_day"][str(x)]+=int(latest>=x)
    for r in result.values():
        r["issuers_without_observations"]=r["selected_issuers"]-r["issuers_with_observations"]
        r["unclassified_slots_for_issuers_without_observations"]=r["issuers_without_observations"]*len(calendar)
        accounted=sum(r[k] for k in ("observed_rows_on_reference","before_first_observed_slots","after_last_observed_slots","internal_unobserved_slots","unclassified_slots_for_issuers_without_observations"))
        if accounted!=r["selected_issuers"]*len(calendar):
            raise ValueError("SLOT_CONSERVATION")
    return {"status":"ISSUER_DEPTH_REVIEW_REQUIRED" if any(r["rows_outside_reference"] or r["issuers_without_observations"] for r in result.values()) else "ISSUER_DEPTH_DIAGNOSTIC_COMPLETE",
        "reference_sessions":len(calendar),"markets":result,"tpex_uses_twse_reference_only":True,
        "before_first_observed_is_not_listing_date":True,"gap_causes_verified":False,
        "official_listing_intervals_verified":False,"approved_training_rows":0,"model_release":"BLOCKED"}
