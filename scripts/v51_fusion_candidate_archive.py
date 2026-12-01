"""Seal Dec 1 financial candidates at actual local creation time, never backdated."""
import argparse
from collections import Counter
from datetime import datetime,timezone
from decimal import Decimal
import hashlib
import hmac
import json
import os
from pathlib import Path
import re
from scripts.v51_daily_increment_research import (SIGNAL,LAG,seed_report,verify_states,
    load_frozen_calendar,validate_manifest,read_bounded,secret_from_key,LIMIT)
from scripts.v51_first_commit_audit import MARKER,MARKER_SHA
from scripts.v51_daily_bundle import file_meta
from scripts.v51_next_lagged_chip import seal,open_state,MAX_STATE
from scripts.v51_local_dashboard import snapshot
from scripts.v51_fundamental_cache import load,path_for,LIMIT as CACHE_LIMIT
from scripts.v51_dashboard_valuation import saved,attach,PINS
from scripts.v51_dashboard_fundamentals import cutoff
from scripts.v51_offline_launch import SEED,CHIP,MANIFEST,CALENDAR,default_vault
from scripts.v51_mops_daily_score import digest

NAME="v51-fusion-candidates-20261201.v51seed"
FLOOR=datetime.fromisoformat("2026-12-01T13:54:32.114836+00:00")
FIELDS=("revenue_yoy_pct","eps_ytd","debt_to_assets_pct","current_ratio","pe","pb","yield_pct")

def key(secret):
    return hmac.digest(secret,b"V51 financial fusion candidates v1","sha256")

def value(v):
    if v is None:
        return None
    if not isinstance(v,Decimal) or not v.is_finite() or abs(v)>Decimal("1e30"):
        raise ValueError("FUSION_NUMERIC")
    return str(v)

def make_rows(details,observed,signal):
    if set(details)!=set(observed) or not 1<=len(details)<=2500:
        raise ValueError("FUSION_ROSTER")
    rows=[]
    for s,r in sorted(details.items()):
        m=r["market"]
        if m not in PINS or not re.fullmatch(r"[1-9][0-9]{3}",s) or s in ("1589","1808"):
            raise ValueError("FUSION_IDENTITY")
        f=observed[s]
        if not set(f)<= {"income","balance","revenue"}:
            raise ValueError("FUSION_SOURCE")
        prov={}
        for k,v in sorted(f.items()):
            stamp=datetime.fromisoformat(v["first_seen"])
            if stamp.utcoffset() is None or stamp>cutoff(signal):
                raise ValueError("FUSION_FUTURE_OBSERVATION")
            prov[k]={"period":v["period"],"first_seen":v["first_seen"]}
        v=r.get("valuation")
        if v is not None:
            if v["market"]!=m or v["name_verified"] is not True:
                raise ValueError("FUSION_VALUATION_IDENTITY")
            prov["valuation"]={"report_date":signal,"captured_at_utc":PINS[m][2],
                "raw_sha256":PINS[m][0],"close_crosschecked":m=="twse"}
        vals=[f.get("revenue",{}).get("yoy"),f.get("income",{}).get("eps_ytd"),
              f.get("balance",{}).get("debt_ratio"),f.get("balance",{}).get("current_ratio")]
        vals+= [v.get(k) if v else None for k in ("pe","pb","yield_pct")]
        rows.append({"market":m,"stock_id":s,"values":[value(x) for x in vals],"source_times":prov})
    return rows

def payload(rows,marker,cache,now):
    if now.utcoffset() is None or now<FLOOR:
        raise ValueError("FUSION_CREATION_TIME")
    return {"schema":"V51_FINANCIAL_FUSION_CANDIDATES_V1","source_signal_date":SIGNAL,
        "local_sealed_at_utc":now.astimezone(timezone.utc).isoformat(),
        "parent_marker_sha256":marker,"fundamental_cache_sha256":cache,
        "valuation_raw_sha256":{m:p[0] for m,p in PINS.items()},
        "fields":list(FIELDS),"rows":rows,"rows_sha256":digest(rows),
        "historical_backfill_approved":False,"approved_training_rows":0,
        "prospective_holdout_started":False,"independent_time_verified":False,
        "research_only":True,"trade_authorized":False,"model_release":"BLOCKED"}

def archive(root,secret,rows,marker,cache,now):
    p=root/NAME
    if os.path.lexists(p):
        before=file_meta(root,p,MAX_STATE+100)
        raw=read_bounded(p,MAX_STATE+100)
        if hashlib.sha256(raw).hexdigest()!=before["sha256"]:
            raise ValueError("FUSION_ARCHIVE_DRIFT")
        prior=open_state(raw,key(secret))
        stamp=datetime.fromisoformat(prior["local_sealed_at_utc"])
        if stamp>now or prior!=payload(rows,marker,cache,stamp) or file_meta(root,p,MAX_STATE+100)!=before:
            raise ValueError("FUSION_ARCHIVE_PARITY")
        return before,prior,False
    obj=payload(rows,marker,cache,now)
    sha=seal(p,key(secret),obj)
    meta=file_meta(root,p,MAX_STATE+100)
    raw=read_bounded(p,MAX_STATE+100)
    if meta["sha256"]!=sha or hashlib.sha256(raw).hexdigest()!=sha or open_state(raw,key(secret))!=obj:
        raise ValueError("FUSION_ARCHIVE_READBACK")
    return meta,obj,True

def run(root,secret,calendar,manifest,prior_chip):
    root=Path(root)
    marker=root/MARKER
    pm=file_meta(root,marker,MAX_STATE+100)
    if pm["sha256"]!=MARKER_SHA:
        raise ValueError("FUSION_PARENT_PIN")
    cache=path_for(root,SIGNAL)
    cm=file_meta(root,cache,CACHE_LIMIT)
    data=snapshot(root,marker,secret,calendar,manifest,prior_chip,with_details=True,with_quotes=True)
    details=data["stock_details"]
    if data["signal_date"]!=SIGNAL or len(details)!=1429:
        raise ValueError("FUSION_COHORT")
    observed=load(root,secret,details,SIGNAL)
    attach(data,saved(root,SIGNAL))
    rows=make_rows(details,observed,SIGNAL)
    if file_meta(root,marker,MAX_STATE+100)!=pm or file_meta(root,cache,CACHE_LIMIT)!=cm:
        raise ValueError("FUSION_SOURCE_DRIFT")
    meta,obj,created=archive(root,secret,rows,pm["sha256"],cm["sha256"],datetime.now(timezone.utc))
    counts=Counter()
    for r in rows:
        counts.update(f for f,v in zip(FIELDS,r["values"]) if v is not None)
        counts["all_seven"]+=int(all(v is not None for v in r["values"]))
    return {"status":"FINANCIAL_FUSION_CANDIDATE_ARCHIVE_VERIFIED","created":created,
        "archive":meta,"source_signal_date":SIGNAL,"local_sealed_at_utc":obj["local_sealed_at_utc"],
        "candidate_rows":len(rows),"numeric_counts":{f:counts[f] for f in (*FIELDS,"all_seven")},
        "rows_sha256":obj["rows_sha256"],"first_observed_financial_cutoff":cutoff(SIGNAL).isoformat(),
        "valuation_captured_after_signal_cutoff":True,"no_backdated_model_features":True,
        "historical_point_in_time_verified":False,"independent_time_verified":False,
        "approved_training_rows":0,"new_predictions_issued":0,"prospective_holdout_started":False,
        "http_request_attempts":0,"production_neon_writes":0,"line_messages_sent":0,
        "model_release":"BLOCKED","trade_authorized":False}

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--root",type=Path,default=Path.home()/"TwStockPrivate")
    p.add_argument("--vault",type=Path)
    a=p.parse_args()
    calendar=load_frozen_calendar(a.root,a.root/CALENDAR)+[LAG]
    manifest=validate_manifest(json.loads(read_bounded(a.root/MANIFEST,LIMIT)))
    proof=seed_report(a.root/SEED)
    report=json.loads(read_bounded(a.root/CHIP,LIMIT))
    from scripts.twse_archive_key_vault import load_archive_key_hex
    secret=secret_from_key(load_archive_key_hex(a.vault or default_vault(os.environ)))
    try:
        _,chip=verify_states(a.root,secret,calendar,proof,report)
        result=run(a.root,secret,calendar+[SIGNAL],manifest,chip)
    finally:
        del secret
    print(json.dumps(result,indent=2,allow_nan=False))

if __name__=="__main__":
    main()
