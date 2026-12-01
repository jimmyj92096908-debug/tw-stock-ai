"""Offline aggregate-only review of the first committed daily research bundle."""
import argparse
from collections import Counter
import json
from pathlib import Path
from scripts.v51_daily_bundle import read_marker
from scripts.v51_session_resume import load_prior
from scripts.v51_daily_increment_research import (
    SIGNAL,LAG,SEED_PIN,STATE_PIN,seed_report,verify_states,load_frozen_calendar,
    validate_manifest,read_bounded,secret_from_key,LIMIT)
from scripts.v51_next_lagged_chip import open_state,MAX_STATE
from scripts.v51_full_scope_technical import join_features,coverage_gate
from scripts.v51_mops_daily_score import digest,score_rows,MANIFEST

def review(root,path,secret,calendar,manifest,prior_chip,*,parent_seed=SEED_PIN,parent_chip=STATE_PIN,on_verified_records=None):
    signal=calendar[-1]
    marker=read_marker(root,path,secret)
    records,chip,queue,seed_sha,chip_sha,marker_sha=load_prior(root,path,secret,calendar)
    proof=marker["technical_proof"]
    if (proof.get("parent_seed_records_sha256")!=parent_seed
        or proof.get("parent_chip_ciphertext_sha256")!=parent_chip):
        raise ValueError("REVIEW_PARENT")
    archive=open_state(read_bounded(root/marker["artifacts"]["archive"]["file"],MAX_STATE+100),secret)
    if (archive.get("archive_type")!="LOCAL_DATED_RESEARCH_SCORES_UNAPPROVED"
        or archive.get("signal_date")!=signal or archive.get("chip_reference_date")!=calendar[-2]
        or archive.get("manifest_sha256")!=MANIFEST
        or archive.get("technical_seed_records_sha256")!=parent_seed
        or archive.get("chip_ciphertext_sha256")!=parent_chip
        or archive.get("trade_authorized") is not False
        or archive.get("prospective_holdout_started") is not False
        or digest(archive["source_receipts"])!=proof["source_receipts_sha256"]):
        raise ValueError("REVIEW_ARCHIVE_BINDING")
    technical=[[r["market"],r["stock_id"],signal,r["technical"]] for r in records]
    joined=join_features(technical,prior_chip,signal=signal)
    if (not coverage_gate(joined,prior_chip) or archive["feature_rows"]!=[list(r) for r in joined]
        or digest(joined)!=proof["joined_feature_sha256"]):
        raise ValueError("REVIEW_FEATURE_PARITY")
    scores=score_rows(manifest["models"],joined)
    if scores!=archive["scores"] or digest(scores)!=proof["research_scores_sha256"]:
        raise ValueError("REVIEW_SCORE_PARITY")
    counts={"technical_rows":len(records),"joined_rows":len(joined),
            "score_rows":sum(map(len,scores.values())),"queue_rows":len(queue),"next_chip_rows":len(chip)}
    if counts!=marker["counts"] or read_marker(root,path,secret)!=marker:
        raise ValueError("REVIEW_COUNTS_OR_DRIFT")
    if on_verified_records is not None:
        on_verified_records(records)
    return {"status":"AUTHENTICATED_DAILY_RESEARCH_BUNDLE_REVIEW_PASS","signal_date":signal,
            "chip_reference_date":calendar[-2],"completion_marker_sha256":marker_sha,
            "technical_records_sha256":seed_sha,"next_chip_ciphertext_sha256":chip_sha,
            "counts":counts,"joined_by_market":dict(Counter(m for m,s,x in joined)),
            "next_chip_by_market":dict(Counter(m for m,s,x in chip)),
            "recomputed_scores_sha256":digest(scores),"archive_score_parity":True,
            "research_only":True,"trade_authorized":False,"model_release":"BLOCKED",
            "official_source_reauthenticated":False,"independent_time_verified":False,
            "prospective_holdout_started":False,"http_request_attempts":0,
            "production_neon_writes":0,"line_messages_sent":0,"new_predictions_issued":0}

def main():
    p=argparse.ArgumentParser(description=__doc__)
    for name in ("root","calendar-supplement","vault","manifest","seed-report","chip-report","marker"):
        p.add_argument("--"+name,required=True,type=Path)
    a=p.parse_args()
    calendar=load_frozen_calendar(a.root,a.calendar_supplement)+[LAG]
    manifest=validate_manifest(json.loads(read_bounded(a.manifest,LIMIT)))
    proof=seed_report(a.seed_report)
    report=json.loads(read_bounded(a.chip_report,LIMIT))
    from scripts.twse_archive_key_vault import load_archive_key_hex
    key=load_archive_key_hex(a.vault)
    try:
        secret=secret_from_key(key)
    finally:
        del key
    try:
        _,prior_chip=verify_states(a.root,secret,calendar,proof,report)
        result=review(a.root,a.marker,secret,calendar+[SIGNAL],manifest,prior_chip)
    finally:
        del secret
    print(json.dumps(result,indent=2,allow_nan=False))

if __name__=="__main__":
    main()
