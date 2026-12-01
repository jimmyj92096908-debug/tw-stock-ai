"""Recover the pinned Dec 1 partial bundle without fetching seven successful sources."""
import argparse
from collections import Counter
from datetime import datetime,timezone
import hashlib
import json
from pathlib import Path
from scripts.v51_daily_increment_research import (
    SIGNAL,LAG,SEED_PIN,STATE_PIN,MANIFEST,seed_report,verify_states,
    load_frozen_calendar,validate_manifest,read_bounded,secret_from_key,LIMIT,
    time_gate,pack_state,join_features,coverage_gate,score_rows,digest,seal,write_json)
from scripts.v51_continuation_seed import readback,check_new_path,MAX_FILE
from scripts.v51_daily_bundle import complete,file_meta
from scripts.v51_next_lagged_chip import open_state,MAX_STATE
from scripts.v51_daily_queue_advance import retrieve,advance_queue,normalized_next,queries,URLS
from scripts.v51_next_session_technical import replay_saved
from scripts.v51_settlement_receipts import replay_day,child
from scripts.v51_mops_daily_score import instant

REPORT="v51-daily-increment-research-20261201-153953115.json"
PINS={
    "status":"DAILY_RESEARCH_SCORES_ENCRYPTED_NEXT_CHIP_PARTIAL",
    "signal_date":SIGNAL,"chip_reference_date":LAG,"manifest_sha256":MANIFEST,
    "archive_file":"v51-daily-research-20261201-20261201-153953115.v51seed",
    "archive_ciphertext_sha256":"c08bf0795a27df3af692a62c3b65aa7f06a93ac60b6a4fb916c09a18d5a69d79",
    "next_technical_seed_file":"v51-continuation-20261201-20261201-153953115.v51seed",
    "next_technical_seed_bytes":29648718,
    "next_technical_seed_records_sha256":"88c05541ffb627a51a36c5bb56ee82d8e0b9e2bde558c4847a75c33395dffb53",
    "technical_rows":1484,"technical_by_market":{"twse":903,"tpex":581},
    "joined_rows":1429,"joined_by_market":{"twse":901,"tpex":528},
    "technical_sha256":"f204bf536ab7b0377bec9e1f6d54f081213eebba85365db2e12ecacd326861d5",
    "joined_sha256":"e02ae16d21bf0a896e7fd4c58b2ce9a0934118445a51c7d1aeab42fd04f84caa",
    "research_score_rows":2858,"research_scores_sha256":"4a8e365a699e047e32e481d74648ca07f7225619f906ef2493248bf7f7e741bc",
    "archive_authenticated_readback":True,"next_technical_seed_authenticated":True,
    "next_technical_seed_not_published":False,"next_institutional_state_not_published":True,
    "research_coverage_gate_passed":True,"model_release":"BLOCKED","trade_authorized":False,
    "prospective_holdout_started":False,"new_predictions_issued":0,"model_fit_runs":0,
    "production_neon_writes":0,"line_messages_sent":0,"http_request_attempts":7,
    "next_chip_http_request_attempts":1,"total_http_request_attempts":8}
SOURCE_PIN="8aa5c9992ebaf432ce28d25354bd38d6434baacf61d55d2c02ff27cd5d56fc7d"
BLOCKED_PIN="b32125d0522389d773814d2be85a9d7363b2c21185aab3d55708a2a8014a18a9"

def admit(r):
    if any(r.get(k)!=v or type(r.get(k)) is not type(v) for k,v in PINS.items()):
        raise ValueError("RECOVERY_PIN_DRIFT")
    p=r["next_technical_seed_proof"]
    expected={"signal_date":SIGNAL,"parent_seed_records_sha256":SEED_PIN,
        "parent_chip_ciphertext_sha256":STATE_PIN,"manifest_sha256":MANIFEST,
        "technical_extension_rows":1484,"technical_extension_sha256":PINS["technical_sha256"],
        "joined_feature_sha256":PINS["joined_sha256"],"research_scores_sha256":PINS["research_scores_sha256"],
        "source_receipts_sha256":SOURCE_PIN,"research_only":True}
    if p!=expected or digest(r["source_receipts"])!=SOURCE_PIN:
        raise ValueError("RECOVERY_PROOF_DRIFT")
    b=r["next_chip_source_receipts"]
    if (len(b)!=1 or b[0].get("market")!="twse" or b[0].get("date")!=SIGNAL
        or b[0].get("status")!="BLOCKED" or b[0].get("error_code")!="BODY_DATE_STATUS"
        or b[0].get("raw_sha256")!=BLOCKED_PIN or b[0].get("size")!=61):
        raise ValueError("RECOVERY_BLOCKED_RECEIPT")
    return p

def verify_partial(root,folder,secret,calendar,manifest,prior_chip,r):
    p=admit(r)
    a=child(root,r["archive_file"])
    t=child(root,r["next_technical_seed_file"])
    am=file_meta(root,a,MAX_STATE+100)
    tm=file_meta(root,t,MAX_FILE)
    if am["sha256"]!=r["archive_ciphertext_sha256"] or tm["bytes"]!=r["next_technical_seed_bytes"]:
        raise ValueError("RECOVERY_FILE_DRIFT")
    raw=read_bounded(a,MAX_STATE+100)
    if hashlib.sha256(raw).hexdigest()!=am["sha256"]:
        raise ValueError("RECOVERY_ARCHIVE_DRIFT")
    archive=open_state(raw,secret)
    if (archive.get("archive_type")!="LOCAL_DATED_RESEARCH_SCORES_UNAPPROVED"
        or archive.get("signal_date")!=SIGNAL or archive.get("chip_reference_date")!=LAG
        or archive.get("manifest_sha256")!=MANIFEST or archive.get("technical_seed_records_sha256")!=SEED_PIN
        or archive.get("chip_ciphertext_sha256")!=STATE_PIN or archive.get("source_receipts")!=r["source_receipts"]
        or archive.get("trade_authorized") is not False or archive.get("prospective_holdout_started") is not False
        or not time_gate(instant(archive["local_archived_utc"]))):
        raise ValueError("RECOVERY_ARCHIVE_BINDING")
    records=[]
    footer=readback(t,secret,calendar+[SIGNAL],p,on_record=records.append,expected_signal=SIGNAL)
    if (footer["seed_records_sha256"]!=r["next_technical_seed_records_sha256"]
        or footer["records"]!=1484 or footer["issuer_counts"]!=r["technical_by_market"]):
        raise ValueError("RECOVERY_SEED_DRIFT")
    tech=[[x["market"],x["stock_id"],SIGNAL,x["technical"]] for x in records]
    joined=join_features(tech,prior_chip,signal=SIGNAL)
    if (not coverage_gate(joined,prior_chip) or len(joined)!=1429
        or digest(joined)!=p["joined_feature_sha256"] or archive["feature_rows"]!=[list(x) for x in joined]):
        raise ValueError("RECOVERY_FEATURE_PARITY")
    scores=score_rows(manifest["models"],joined)
    if scores!=archive["scores"] or digest(scores)!=p["research_scores_sha256"]:
        raise ValueError("RECOVERY_SCORE_PARITY")
    # Reauthenticate all seven saved bodies, never fetch them.
    rows,actions=replay_day(folder,archive,SIGNAL,[(m,s) for m,s,x in joined])
    if len(rows)!=len(joined) or actions:
        raise ValueError("RECOVERY_SOURCE_COHORT")
    failed=r["next_chip_source_receipts"][0]
    failed_raw,_=replay_saved(folder,{**failed,"kind":"institutional"},URLS["twse"],queries(SIGNAL)["twse"])
    obj=json.loads(failed_raw)
    diagnostic={k:obj[k] for k in ("stat","date") if isinstance(obj.get(k),(str,int)) and len(str(obj[k]))<=120}
    if file_meta(root,a,MAX_STATE+100)!=am or file_meta(root,t,MAX_FILE)!=tm:
        raise ValueError("RECOVERY_FILE_CHANGED")
    return a,t,records,diagnostic

def finish(root,secret,calendar,manifest,prior_chip,queue,r,folder,output,chip_path,marker_path):
    if output.suffix!=".json" or output.parent.resolve()!=root.resolve() or output.exists() or output.is_symlink():
        raise ValueError("RECOVERY_OUTPUT")
    if any(p.parent.resolve()!=root.resolve() for p in (chip_path,marker_path)) or chip_path.resolve()==marker_path.resolve():
        raise ValueError("RECOVERY_PATH")
    if list(root.glob("v51-daily-complete-20261201-*.v51seed")):
        raise ValueError("RECOVERY_ALREADY_COMPLETED")
    check_new_path(chip_path)
    check_new_path(marker_path)
    a,t,records,diagnostic=verify_partial(root,folder,secret,calendar,manifest,prior_chip,r)
    if not time_gate(datetime.now(timezone.utc)):
        raise ValueError("RECOVERY_TIME_GATE")
    dest=output.with_suffix("")
    dest.mkdir(exist_ok=False)
    result={**r,"recovery_of":REPORT,"original_source_folder":folder.name,
            "prior_blocked_chip_receipts":r["next_chip_source_receipts"],
            "prior_blocked_body_diagnostic":diagnostic,"reused_source_receipts":7,
            "new_price_action_http_requests":0,"partial_score_parity_verified":True,
            "original_archive_and_technical_seed_reused":True}
    print("Original blocked response:",json.dumps(diagnostic,ensure_ascii=False),flush=True)
    bodies,receipts,attempts=retrieve(dest,SIGNAL,time_gate)
    result.update(next_chip_source_receipts=receipts,next_chip_http_request_attempts=attempts,
                  recovery_http_request_attempts=attempts,total_http_request_attempts=8+attempts,
                  recovery_institutional_source_folder=dest.name)
    if len(bodies)==2:
        sessions=(calendar+[SIGNAL])[-20:]
        next_queue,sums,stats=advance_queue(calendar[-20:],SIGNAL,queue,bodies)
        next_chip=normalized_next([pack_state(x) for x in records],sums,SIGNAL)
        state={"date":SIGNAL,"sessions":sessions,"institutional_states":next_queue,
               "normalized_chip":next_chip,"seed_records_sha256":r["next_technical_seed_records_sha256"],
               "source_receipts":receipts,"parent_chip_ciphertext_sha256":STATE_PIN,"research_only":True}
        state_sha=seal(chip_path,secret,state)
        result.update(status="DAILY_RESEARCH_AND_BOTH_NEXT_STATES_ENCRYPTED",
                      next_institutional_state_not_published=False,next_chip_state_authenticated=True,
                      next_chip_state_file=chip_path.name,next_chip_state_bytes=chip_path.stat().st_size,
                      next_chip_ciphertext_sha256=state_sha,next_chip_queue_rows=len(next_queue),
                      next_chip_queue_sha256=digest(next_queue),next_chip_strict20_by_market=dict(Counter(m for m,s in sums)),
                      next_chip_normalized_rows=len(next_chip),next_chip_normalized_by_market=dict(Counter(x[0] for x in next_chip)),
                      next_chip_normalized_sha256=digest(next_chip),next_chip_daily_window_report=stats,next_chip_sessions=sessions)
        marker,sha=complete(root,secret,calendar+[SIGNAL],manifest,prior_chip,result,a,t,chip_path,marker_path)
        result.update(status="DAILY_RESEARCH_BUNDLE_COMMITTED",completion_marker_authenticated=True,
                      completion_marker_file=marker_path.name,completion_marker_sha256=sha,
                      completed_bundle_payload_sha256=digest(marker))
    write_json(output,result)
    return result

def main():
    p=argparse.ArgumentParser(description=__doc__)
    for n in ("root","calendar-supplement","vault","manifest","seed-report","chip-report","output","next-chip-state","completion-marker"):
        p.add_argument("--"+n,type=Path,required=True)
    p.add_argument("--retry-institutional",action="store_true",required=True)
    a=p.parse_args()
    r=json.loads(read_bounded(a.root/REPORT,LIMIT))
    admit(r)
    calendar=load_frozen_calendar(a.root,a.calendar_supplement)+[LAG]
    manifest=validate_manifest(json.loads(read_bounded(a.manifest,LIMIT)))
    proof=seed_report(a.seed_report)
    prior=json.loads(read_bounded(a.chip_report,LIMIT))
    from scripts.twse_archive_key_vault import load_archive_key_hex
    key=load_archive_key_hex(a.vault)
    try:
        secret=secret_from_key(key)
    finally:
        del key
    try:
        _,chip,queue=verify_states(a.root,secret,calendar,proof,prior,with_queue=True)
        result=finish(a.root,secret,calendar,manifest,chip,queue,r,(a.root/REPORT).with_suffix(""),
                      a.output,a.next_chip_state,a.completion_marker)
    finally:
        del secret
    print(json.dumps(result,indent=2,allow_nan=False))

if __name__=="__main__":
    main()
