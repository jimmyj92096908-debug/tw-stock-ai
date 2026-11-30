"""Prioritize missing institutional cache dates by recoverable strict20 date windows.

Calendar-only upper bounds; no issuer-level or publication-time proof, no HTTP.
"""
import argparse
from collections import Counter,defaultdict
import hashlib
import json
from pathlib import Path
from scripts.v51_institutional_daily_windows import run as windows
from scripts.v51_institutional_cache_inventory import FOLDERS,filename_date
from scripts.v51_issuer_depth import load_frozen_calendar,EXPECTED_HASH
from scripts.v51_archive_reconcile import _is_reparse

PINS={
 "twse":(932662,419483,"9e39fafb402fa8b7f3d775864fc4d63229ee0ecc0b86dc70b5bccf3ed6b48901","9046ab95a64f9717e2a4e869d4248dbfb9a2696c926ba89a66417c6097826175"),
 "tpex":(670618,249528,"6a578bf25a8a57029c34c6951fefd1d50ddf14299b2d448bae0bc3ab64702c75","fc0a8ba483e65a8f16f4279f278af27ff99eb9f99125618d7605e4b087c44c23")}

def date_sets(root,calendar):
    out={}
    ref=set(calendar)
    for m,name in FOLDERS.items():
        f=root/name
        if not f.is_dir() or _is_reparse(f) or not f.resolve().is_relative_to(root.resolve()):
            raise ValueError("CACHE_DIRECTORY")
        paths=list(f.iterdir())
        if len(paths)>5000:
            raise ValueError("FILE_LIMIT")
        counts=Counter()
        for p in paths:
            if _is_reparse(p):
                raise ValueError("REPARSE")
            if p.is_file() and p.suffix.lower() in (".json",".gz"):
                d=filename_date(p.name)
                if d not in ref:
                    raise ValueError("UNEXPECTED_DATE")
                counts[d]+=1
        expected=2 if m=="twse" else 1
        if len(counts)!=919 or set(counts.values())!={expected}:
            raise ValueError("PINNED_FILENAME_ROSTER")
        out[m]=set(counts)
    if out["twse"]!=out["tpex"]:
        raise ValueError("MARKET_DATE_ROSTER_DIVERGES")
    return out["twse"]

def plan(calendar,available,limit=24):
    if not 0<=limit<=100 or len(calendar)!=len(set(calendar)) or calendar!=sorted(calendar) or not available<=set(calendar):
        raise ValueError("PLAN_INPUT")
    missing=set(calendar)-available
    dependencies={i:frozenset(calendar[i-19:i+1])&missing for i in range(19,len(calendar))}
    before=sum(not v for v in dependencies.values())
    groups=defaultdict(list)
    for i,v in dependencies.items():
        if v:
            groups[v].append(i)
    # Greedy batch of at most limit missing days, optimizing newly unlocked
    # calendar windows per added day; ties favor recent dates, deterministically.
    chosen=set()
    steps=[]
    while len(chosen)<min(limit,len(missing)):
        options={}
        remaining=limit-len(chosen)
        for dep in groups:
            extra=dep-chosen
            if not extra or len(extra)>remaining:
                continue
            if extra in options:
                continue
            updated=chosen|extra
            gain=sum(len(ix) for k,ix in groups.items() if k<=updated and not k<=chosen)
            options[extra]=gain
        if not options:
            break
        best=max(options,key=lambda x:(options[x]/len(x),options[x],max(x),tuple(sorted(x))))
        gain=options[best]
        chosen.update(best)
        steps.append({"dates":sorted(best),"newly_unlocked_calendar_windows_upper_bound":gain,
                      "cumulative_days":len(chosen)})
    after=before+sum(len(ix) for k,ix in groups.items() if k<=chosen)
    if after-before!=sum(s["newly_unlocked_calendar_windows_upper_bound"] for s in steps):
        raise ValueError("GAIN_CONSERVATION")
    return {"reference_sessions":len(calendar),"existing_cache_dates":len(available),
            "missing_dates":len(missing),"missing_by_year":dict(sorted(Counter(d[:4] for d in missing).items())),
            "calendar_strict20_dates_before":before,
            "calendar_strict20_dates_after_hypothetical_batch":after,
            "additional_calendar_windows_upper_bound":after-before,
            "maximum_calendar_windows_if_all_dates_available":max(0,len(calendar)-19),
            "selected_dates":sorted(chosen),"batch_steps":steps,
            "remaining_missing_dates":sorted(missing-chosen)}

def run(root,calendar):
    proof=windows(root,calendar)
    for m,p in PINS.items():
        a=proof["markets"][m]
        if (a["counts"]["ARITHMETIC_MATCH"],a["counts"]["strict20_window_rows"],
            a["arithmetic_rows_sha256"],a["strict20_windows_sha256"])!=p:
            raise ValueError("PINNED_WINDOWS_DRIFT")
    available=date_sets(root,calendar)
    r=plan(calendar,available)
    if r["missing_dates"]!=297 or r["calendar_strict20_dates_before"]<proof["common_strict20_window_dates"]:
        raise ValueError("BASELINE_DRIFT")
    return {"status":"INSTITUTIONAL_GAP_PRIORITY_PLAN_COMPLETE","reference_sha256":EXPECTED_HASH,
            **r,"observed_issuer_window_dates":proof["common_strict20_window_dates"],
            "batch_date_sha256":hashlib.sha256(json.dumps(r["selected_dates"],separators=(",",":")).encode()).hexdigest(),
            "maximum_http_requests_if_one_per_market_per_date":2*len(r["selected_dates"]),
            "calendar_gain_is_upper_bound_not_issuer_coverage":True,
            "historical_publication_time_verified":False,"approved_training_rows":0,
            "http_requests":0,"model_fit_runs":0,"production_neon_writes":0,
            "line_messages_sent":0,"model_release":"BLOCKED"}

if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--root",type=Path,required=True)
    p.add_argument("--calendar-supplement",type=Path,required=True)
    a=p.parse_args()
    print(json.dumps(run(a.root,load_frozen_calendar(a.root,a.calendar_supplement)),indent=2,allow_nan=False))
