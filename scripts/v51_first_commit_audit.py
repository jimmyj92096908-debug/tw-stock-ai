"""Replay the first completed Dec 1 research bundle and both recovered institutional sources."""
import argparse
from datetime import datetime,timedelta,timezone
import json
from pathlib import Path
from scripts.v51_daily_increment_research import (
    SIGNAL,LAG,seed_report,verify_states,load_frozen_calendar,validate_manifest,
    read_bounded,secret_from_key,LIMIT,pack_state)
from scripts.v51_daily_bundle import read_marker,file_meta
from scripts.v51_daily_bundle_review import review
from scripts.v51_next_lagged_chip import open_state,MAX_STATE
from scripts.v51_daily_queue_advance import advance_queue,normalized_next,queries,URLS,inspect,decode
from scripts.v51_next_session_technical import replay_saved
from scripts.v51_mops_daily_score import digest
from scripts.v51_offline_launch import SEED,CHIP,MANIFEST,CALENDAR,default_vault
from scripts.v51_full_scope_technical import _is_reparse
from scripts.v51_settlement_receipts import replay_day
from scripts.v51_research_settlement import selections
import os

MARKER="v51-daily-complete-20261201-evening.v51seed"
MARKER_SHA="59931f4e97f4041a03bbdbd5b1d488ed1a89f3eef7ce85e6ad7a7fc7708716bc"
SOURCE_FOLDER="v51-daily-recovery-20261201-evening"
QUOTE_FOLDER="v51-daily-increment-research-20261201-153953115"
PINS={
 "twse":("c6882d2ad47b4c02cfa8c819c14b96e47c9d6f2f5870bfdaeacabf2bf8f6d31f",196699,"2026-12-01T13:54:11.520203+00:00",1085),
 "tpex":("35fddc251539d8f7be3e4240e7534417639d6c0fbf0e38d39e97ecba648ff621",144974,"2026-12-01T13:54:32.114836+00:00",781)}

def replay_chip(folder,recs):
    if [r.get("market") for r in recs]!=["twse","tpex"]:
        raise ValueError("FIRST_CHIP_ROSTER")
    bodies={}
    for rec in recs:
        m=rec["market"]
        sha,n,stamp,count=PINS[m]
        if ((rec.get("raw_sha256"),rec.get("size"),rec.get("captured_at_utc"))!=(sha,n,stamp)
            or rec.get("date")!=SIGNAL or rec.get("status")!="ARITHMETIC_CANDIDATE"):
            raise ValueError("FIRST_CHIP_PIN")
        raw,_=replay_saved(folder,{**rec,"kind":"institutional"},URLS[m],queries(SIGNAL)[m])
        counts=inspect(raw,m,SIGNAL)
        if counts!=rec["counts"] or counts["ARITHMETIC_MATCH"]!=count:
            raise ValueError("FIRST_CHIP_ARITHMETIC")
        bodies[m]=decode(raw)
    return bodies

def audit(root,secret,calendar,manifest,prior_chip,prior_queue):
    root=Path(root)
    if any(_is_reparse(p) for p in (root,*root.parents)):
        raise ValueError("FIRST_ROOT")
    path=root/MARKER
    if sorted(root.glob("v51-daily-complete-20261201-*.v51seed"))!=[path]:
        raise ValueError("FIRST_MARKER_ROSTER")
    meta=file_meta(root,path,MAX_STATE+100)
    if meta["sha256"]!=MARKER_SHA:
        raise ValueError("FIRST_MARKER_PIN")
    marker=read_marker(root,path,secret)
    records=[]
    health=review(root,path,secret,calendar+[SIGNAL],manifest,prior_chip,on_verified_records=records.extend)
    chip_path=root/marker["artifacts"]["chip"]["file"]
    state=open_state(read_bounded(chip_path,MAX_STATE+100),secret)
    bodies=replay_chip(root/SOURCE_FOLDER,state["source_receipts"])
    queue,sums,_=advance_queue(calendar[-20:],SIGNAL,prior_queue,bodies)
    norm=normalized_next([pack_state(x) for x in records],sums,SIGNAL)
    if (queue!=state["institutional_states"] or norm!=state["normalized_chip"]
        or digest(queue)!=marker["next_chip_queue_sha256"] or digest(norm)!=marker["next_chip_normalized_sha256"]):
        raise ValueError("FIRST_SOURCE_QUEUE_PARITY")
    archive=open_state(read_bounded(root/marker["artifacts"]["archive"]["file"],MAX_STATE+100),secret)
    cohort,_=selections(archive["scores"])
    replay_day(root/QUOTE_FOLDER,archive,SIGNAL,cohort)
    if read_marker(root,path,secret)!=marker or file_meta(root,path,MAX_STATE+100)!=meta:
        raise ValueError("FIRST_MARKER_DRIFT")
    return {**health,"status":"FIRST_COMPLETE_RESEARCH_SOURCE_REPLAY_PASS",
            "saved_institutional_receipts_replayed":2,"saved_quote_action_receipts_replayed":7,
            "next_queue_reproduced_from_prior_and_sources":True,"next_chip_reproduced":True,
            "strict20_queue_rows":len(sums),"next_session_parent_available":True,
            "next_session_calendar_independently_verified":False,"next_session_retrieval_authorized":False,
            "source_bytes_replayed_not_independently_retrieved":True}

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
    key=load_archive_key_hex(a.vault or default_vault(os.environ))
    try:
        secret=secret_from_key(key)
    finally:
        del key
    try:
        _,chip,queue=verify_states(a.root,secret,calendar,proof,report,with_queue=True)
        result=audit(a.root,secret,calendar,manifest,chip,queue)
    finally:
        del secret
    print(json.dumps(result,indent=2,allow_nan=False))

if __name__=="__main__":
    main()
