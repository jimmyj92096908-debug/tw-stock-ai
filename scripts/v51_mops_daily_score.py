"""Read-only owner-pinned candidate validation and unverified daily cohort dry-run."""
import argparse
from datetime import date, datetime, time, timedelta, timezone
import hashlib
import json
import math
from pathlib import Path
import re
import numpy as np
from scripts.v51_mops_candidate_freeze import NAMES, score_ranked, LAST_REFERENCE, HORIZON
from scripts.v51_mops_multiyear import read_bounded
from scripts.v51_integrated_ridge_research import cross_rank
from scripts.v51_issuer_3416_cash_capture import write_json
from scripts.v51_research_snapshot import enc

MANIFEST="d918608c43303d9fba7eb9b165eb101474ce036ea19bd086e22a45149997beff"
COEFFICIENTS=dict(zip(NAMES,("a13d27fc511245fdb8ef032cf35dc90176f58f4f4adb82e17b1c34cadd742397",
                            "d561c9059d69c849a577287aab308550446dbcc57937c8efc60e3a9d66bbaaac")))
CONTRACT="existing lag1 pooled cross-sectional ranked technical12 plus chip3"
TW=timezone(timedelta(hours=8))
LIMIT=16*1024*1024

def digest(obj):
    return hashlib.sha256(enc(obj)).hexdigest()

def instant(value):
    d=datetime.fromisoformat(value)
    if d.utcoffset() is None:
        raise ValueError("TIMEZONE_REQUIRED")
    return d.astimezone(timezone.utc)

def day(value):
    d=date.fromisoformat(value)
    if d.isoformat()!=value:
        raise ValueError("DAY_FORMAT")
    return d

def validate_manifest(r):
    if r.get("manifest_sha256")!=MANIFEST or digest({k:v for k,v in r.items() if k!="manifest_sha256"})!=MANIFEST:
        raise ValueError("OWNER_MANIFEST_DRIFT")
    if (r["status"]!="FROZEN_20D_RESEARCH_CANDIDATES_ONLY" or r["model_release"]!="BLOCKED"
        or r["training_reference_cutoff"]!=LAST_REFERENCE or r["feature_contract"]!=CONTRACT
        or r["horizon_sessions"]!=HORIZON or set(r["models"])!=set(NAMES)):
        raise ValueError("MODEL_CONTRACT")
    if instant(r["local_observed_utc"])!=instant("2026-12-01T02:21:41.665093+00:00"):
        raise ValueError("FREEZE_TIME_DRIFT")
    for k,m in r["models"].items():
        if (m["coefficient_payload_sha256"]!=COEFFICIENTS[k] or m["training_rows"]!=981464
            or m["training_signal_dates"]!=795 or m["last_training_exit"]!=LAST_REFERENCE):
            raise ValueError("MODEL_IDENTITY")
        score_ranked(m,np.zeros((1,15)))
    return r

def validate_cohort(r,freeze,now):
    if set(r)!={"status","feature_contract","signal_date","chip_reference_date","observed_utc","rows"} or r["status"]!="OWNER_COHORT_UNVERIFIED" or r["feature_contract"]!=CONTRACT:
        raise ValueError("COHORT_SCHEMA")
    signal,chip=day(r["signal_date"]),day(r["chip_reference_date"])
    observed=instant(r["observed_utc"])
    if now.utcoffset() is None:
        raise ValueError("CLOCK_TIMEZONE")
    close=datetime.combine(signal,time(13,30),TW)
    if not chip<signal or close<=freeze or not close<=observed<=now or now.astimezone(TW).date()!=signal:
        raise ValueError("COHORT_TIME_GATE")
    if not isinstance(r["rows"],list) or not 10<=len(r["rows"])<=5000:
        raise ValueError("COHORT_SIZE")
    rows=[]
    for v in r["rows"]:
        if not isinstance(v,dict) or set(v)!={"market","stock_id","features"}:
            raise ValueError("ROW_SCHEMA")
        m,s,x=v["market"],v["stock_id"],v["features"]
        if m not in ("twse","tpex") or not isinstance(s,str) or not re.fullmatch(r"[0-9]{4}",s) or s in ("1589","1808"):
            raise ValueError("ROW_IDENTITY")
        if not isinstance(x,list) or len(x)!=15 or any(type(z) not in (float,int) or not math.isfinite(z) for z in x):
            raise ValueError("FEATURE_VECTOR")
        rows.append((m,s,x))
    rows.sort(key=lambda x:x[:2])
    if len({(m,s) for m,s,x in rows})!=len(rows) or len({s for m,s,x in rows})!=len(rows) or {m for m,s,x in rows}!={"twse","tpex"}:
        raise ValueError("COHORT_IDENTITY")
    return rows

def score_rows(models,rows):
    ranked=cross_rank(np.asarray([x for m,s,x in rows],dtype=float))
    result={}
    for name in NAMES:
        pred=score_ranked(models[name],ranked)
        order=np.argsort(-pred,kind="stable")
        result[name]=[{"market":rows[i][0],"stock_id":rows[i][1],"research_score":float(pred[i]),
                       "rank":j+1,"top20pct":j<math.ceil(len(rows)*.2)} for j,i in enumerate(order)]
    return result

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--manifest",required=True,type=Path)
    p.add_argument("--cohort",type=Path)
    p.add_argument("--output",type=Path)
    a=p.parse_args()
    if bool(a.cohort)!=bool(a.output):
        p.error("cohort and output must be paired")
    manifest=validate_manifest(json.loads(read_bounded(a.manifest,LIMIT)))
    result={"status":"PINNED_RESEARCH_MODELS_VALIDATED","manifest_sha256":MANIFEST,
            "coefficient_sha256":COEFFICIENTS,"models_validated":2,
            "model_fit_runs":0,"predictions_issued":0,"prospective_holdout_started":False,
            "production_neon_writes":0,"line_messages_sent":0,"model_release":"BLOCKED"}
    if a.cohort:
        if a.output.exists():
            raise ValueError("output exists")
        raw=read_bounded(a.cohort,LIMIT)
        cohort=json.loads(raw)
        now=datetime.now(timezone.utc)
        rows=validate_cohort(cohort,instant(manifest["local_observed_utc"]),now)
        result.update(status="UNVERIFIED_OWNER_COHORT_SCORING_DRY_RUN",signal_date=cohort["signal_date"],
                      cohort_raw_sha256=hashlib.sha256(raw).hexdigest(),row_count=len(rows),
                      local_scored_utc=now.isoformat(),scores=score_rows(manifest["models"],rows),
                      official_source_verified=False,prior_session_verified=False,
                      live_feature_parity_verified=False,current_listing_roster_verified=False,
                      local_time_not_independently_attested=True,not_prospective_prediction=True)
        write_json(a.output,result)
    print(json.dumps({k:v for k,v in result.items() if k!="scores"},indent=2,allow_nan=False))

if __name__=="__main__":
    main()
