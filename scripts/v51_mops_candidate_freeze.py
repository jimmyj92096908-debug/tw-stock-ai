"""Freeze two 20-session research candidates. Does not issue predictions or deploy."""
import argparse
from datetime import datetime, timezone
import hashlib
import json
import math
from pathlib import Path
import numpy as np
from scripts.v51_mops_overlay_ridge import PairedPanel, load_overlay, COLS, PINS
from scripts.v51_expanded_chip_fixed_research import FEATURE_SHA
from scripts.v51_expanded_chip_join import run as join_run
from scripts.v51_daily_chip_research import fit
from scripts.v51_mops_strict_overlay import MAX_BINDING
from scripts.v51_mops_multiyear import read_bounded
from scripts.v51_issuer_depth import load_frozen_calendar
from scripts.v51_issuer_3416_cash_capture import write_json
from scripts.v51_research_snapshot import enc

HORIZON=20
LAST_REFERENCE="2026-11-27"
NAMES=("raw_price_training","partial_cash_overlay_training")

def check_risk(r):
    if (r.get("status")!="PAIRED_CASH_OVERLAY_RISK_DIAGNOSTIC_COMPLETE" or
        r.get("prior_research_metrics_reproduced") is not True or
        r.get("keyed_feature_sha256")!=FEATURE_SHA or r.get("model_release")!="BLOCKED" or
        r.get("research_rows")!=1005064 or r.get("model_fit_runs")!=8):
        raise ValueError("RISK_REPORT_PROVENANCE")
    result=[x for x in r["results"] if (x["year"],x["horizon"])==("2026",20)]
    if len(result)!=1:
        raise ValueError("RISK_RESULT_IDENTITY")
    for name,expected in zip(NAMES,(.022943100277780903,.04403744658066633)):
        d=result[0]["risk_diagnostics"][name]
        if d["complete_windows"]!=10 or d["scheduled_windows"]!=10 or not math.isclose(
            d["slippage_bps_per_side"]["10"]["strategy_complete_window_sequence"]["compound"],
            expected,rel_tol=1e-9,abs_tol=1e-11):
            raise ValueError("RISK_RESULT_DRIFT")

def pack_model(model,days,calendar):
    mu,std,w,b,n,nd=model
    mu,std,w=(np.asarray(x,dtype=float) for x in (mu,std,w))
    if any(x.shape!=(15,) or not np.isfinite(x).all() for x in (mu,std,w)) or np.any(std<=0) or not math.isfinite(b):
        raise ValueError("MODEL_VECTOR")
    eligible=[i for i,a in sorted(days.items()) if i+HORIZON<len(calendar) and np.isfinite(a[:,16]).any()]
    if not eligible or len(eligible)!=nd or sum(int(np.isfinite(days[i][:,16]).sum()) for i in eligible)!=n:
        raise ValueError("TRAINING_MATURITY")
    payload={"horizon_sessions":HORIZON,"feature_columns":list(COLS),
             "mean":mu.tolist(),"std":std.tolist(),"weights":w.tolist(),"intercept":float(b),
             "training_rows":int(n),"training_signal_dates":int(nd),
             "last_training_signal":calendar[eligible[-1]],"last_training_exit":calendar[eligible[-1]+HORIZON]}
    return {**payload,"coefficient_payload_sha256":hashlib.sha256(enc(payload)).hexdigest()}

def score_ranked(model,x):
    payload={k:v for k,v in model.items() if k!="coefficient_payload_sha256"}
    if hashlib.sha256(enc(payload)).hexdigest()!=model["coefficient_payload_sha256"]:
        raise ValueError("MODEL_DIGEST")
    if payload["horizon_sessions"]!=HORIZON or payload["feature_columns"]!=list(COLS):
        raise ValueError("MODEL_SCHEMA")
    x=np.asarray(x,dtype=float)
    mu,std,w=(np.asarray(payload[k],dtype=float) for k in ("mean","std","weights"))
    if x.ndim!=2 or x.shape[1]!=15 or not np.isfinite(x).all() or any(
        v.shape!=(15,) or not np.isfinite(v).all() for v in (mu,std,w)) or np.any(std<=0):
        raise ValueError("FEATURE_VECTOR")
    p=(x-mu)/std@w+payload["intercept"]
    if not np.isfinite(p).all():
        raise ValueError("PRED_NONFINITE")
    return p

def main():
    p=argparse.ArgumentParser(description=__doc__)
    for name in ("root","calendar-supplement","vault","overlay-report","risk-report","output"):
        p.add_argument("--"+name,required=True,type=Path)
    a=p.parse_args()
    if a.output.exists():
        raise ValueError("output exists")
    risk_raw=read_bounded(a.risk_report,MAX_BINDING)
    check_risk(json.loads(risk_raw))
    calendar=load_frozen_calendar(a.root,a.calendar_supplement)
    if calendar[-1]!=LAST_REFERENCE:
        raise ValueError("REFERENCE_CUTOFF_DRIFT")
    overlay=load_overlay(json.loads(read_bounded(a.overlay_report,MAX_BINDING)),calendar)
    panel=PairedPanel(calendar,overlay)
    from scripts.twse_archive_key_vault import load_archive_key_hex
    key=load_archive_key_hex(a.vault)
    try:
        proof=join_run(a.root,calendar,key,on_lag1=panel.receive)
    finally:
        del key
    raw,corrected,meta=panel.finish_pair(proof)
    if meta["overlay_retained_counts"]!={"5":6603,"20":30820}:
        raise ValueError("OVERLAY_RETENTION")
    models={name:pack_model(fit(days,len(calendar),HORIZON,COLS),days,calendar)
            for name,days in zip(NAMES,(raw,corrected))}
    if len({(r["training_rows"],r["training_signal_dates"],r["last_training_exit"]) for r in models.values()})!=1:
        raise ValueError("TRAIN_COHORT")
    report={"status":"FROZEN_20D_RESEARCH_CANDIDATES_ONLY",
            "local_observed_utc":datetime.now(timezone.utc).isoformat(),
            "training_reference_cutoff":LAST_REFERENCE,"historical_feature_sha256":FEATURE_SHA,
            "overlay_hashes":{str(h):v for h,v in PINS.items()},
            "local_risk_report_sha256":hashlib.sha256(risk_raw).hexdigest(),
            "fixed_ridge_lambda":2,"training_label_clip":[-.5,.5],
            "feature_contract":"existing lag1 pooled cross-sectional ranked technical12 plus chip3",
            "score_input_already_ranked":True,"horizon_sessions":HORIZON,
            "research_protocol":{"candidate_names":list(NAMES),"selection_fraction":.2,
                "same_prediction_cohort_equal_weight_benchmark":True,
                "slippage_bps_per_side":[0,10,25,50],"primary_slippage_bps_per_side":10,
                "no_outcome_based_prediction_filtering":True,
                "prospective_signal_must_follow_actual_freeze_time":True,
                "no_retraining_during_fixed_candidate_comparison":True},
            "models":models,"model_fit_runs":2,"research_candidate_artifacts_persisted":2,
            "predictions_issued":0,"prospective_holdout_started":False,
            "local_time_not_independently_attested":True,"historical_publication_time_verified":False,
            "cash_entitlement_verified":False,"corporate_action_coverage_verified":False,
            "survivorship_bias_present":True,"partial_overlay_not_total_return":True,
            "approved_training_rows":0,"approved_total_return_rows":0,"model_selected":False,
            "production_neon_writes":0,"line_messages_sent":0,"http_requests":0,"model_release":"BLOCKED"}
    report["manifest_sha256"]=hashlib.sha256(enc(report)).hexdigest()
    write_json(a.output,report)
    print(json.dumps({**report,"models":{k:{q:v for q,v in r.items() if q not in ("mean","std","weights","intercept")} for k,r in models.items()}},indent=2,allow_nan=False))

if __name__=="__main__":
    main()
