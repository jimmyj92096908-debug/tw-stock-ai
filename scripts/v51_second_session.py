"""Controlled second-session research continuation; no unattended schedule or backdating."""
import argparse
from datetime import datetime,timedelta,timezone
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
from scripts.v51_first_commit_audit import MARKER,MARKER_SHA
from scripts.v51_offline_launch import CALENDAR,MANIFEST,default_vault,child_env
from scripts.v51_daily_increment_research import (
    LAG,load_frozen_calendar,validate_manifest,read_bounded,secret_from_key,LIMIT)
from scripts.v51_daily_bundle import file_meta
from scripts.v51_next_lagged_chip import MAX_STATE
from scripts.v51_session_resume import session_calendar,load_prior
from scripts.v51_continuation_seed import _is_reparse

DAY="2026-12-02"
TAIL=b'["2026-12-01","2026-12-02"]'
TAIL_SHA=hashlib.sha256(TAIL).hexdigest()
TAIL_NAME="v51-session-tail-20261202.json"
REPORT="v51-daily-increment-research-20261202-controlled.json"
ARCHIVE="v51-daily-research-20261202-controlled.v51seed"
TECH="v51-continuation-20261202-controlled.v51seed"
CHIP="v51-chip-state-20261202-controlled.v51seed"
COMPLETE="v51-daily-complete-20261202-controlled.v51seed"
TW=timezone(timedelta(hours=8))

def gate(now):
    if now.utcoffset() is None:
        raise ValueError("SECOND_NAIVE_TIME")
    t=now.astimezone(TW)
    return t.date().isoformat()==DAY and (t.hour,t.minute)>=(20,30)

def plan(root,vault,now):
    root=Path(root)
    if any(_is_reparse(x) for x in (root,*root.parents)):
        raise ValueError("SECOND_ROOT")
    if list(root.glob("v51-daily-complete-20261202-*.v51seed")):
        return "SECOND_MARKER_EXISTS_REVIEW_REQUIRED",[]
    output=root/REPORT
    if any(os.path.lexists(p) for p in (output,output.with_suffix(""),root/ARCHIVE,root/TECH,root/CHIP,root/COMPLETE)):
        return "SECOND_EXISTING_ATTEMPT_PRESERVED",[]
    if sorted(root.glob("v51-daily-complete-20261201-*.v51seed"))!=[root/MARKER]:
        raise ValueError("SECOND_PARENT_ROSTER")
    if file_meta(root,root/MARKER,MAX_STATE+100)["sha256"]!=MARKER_SHA:
        raise ValueError("SECOND_PARENT_PIN")
    tail=root/TAIL_NAME
    if os.path.lexists(tail) and (_is_reparse(tail) or read_bounded(tail,1024)!=TAIL):
        raise ValueError("SECOND_TAIL_DRIFT")
    if not gate(now):
        return "SECOND_OUTSIDE_EXECUTION_WINDOW",[]
    return "SECOND_READY_FOR_EXPLICIT_RESEARCH_RETRIEVAL",[
        "-X","utf8","-B","-m","scripts.v51_daily_increment_research",
        "--root",str(root),"--calendar-supplement",str(root/CALENDAR),"--vault",str(vault),
        "--manifest",str(root/MANIFEST),"--signal-date",DAY,
        "--session-tail",str(tail),"--session-tail-sha256",TAIL_SHA,"--prior-marker",str(root/MARKER),
        "--output",str(output),"--research-archive",str(root/ARCHIVE),"--next-technical-seed",str(root/TECH),
        "--next-chip-state",str(root/CHIP),"--completion-marker",str(root/COMPLETE),"--retrieve-after-close"]

def preflight(root,secret):
    base=load_frozen_calendar(root,root/CALENDAR)+[LAG]
    calendar=session_calendar(base,json.loads(TAIL),DAY)
    validate_manifest(json.loads(read_bounded(root/MANIFEST,LIMIT)))
    records,chip,queue,seed,chip_sha,marker_sha=load_prior(root,root/MARKER,secret,calendar)
    if marker_sha!=MARKER_SHA or (len(records),len(chip),len(queue))!=(1484,1426,1866):
        raise ValueError("SECOND_PARENT_PARITY")
    return {"status":"SECOND_SESSION_PARENT_PREFLIGHT_PASS","signal_date":DAY,"chip_reference_date":calendar[-1],
            "parent_marker_sha256":marker_sha,"parent_technical_rows":len(records),
            "parent_normalized_chip_rows":len(chip),"parent_queue_rows":len(queue),
            "session_tail_sha256":TAIL_SHA,"planned_session_not_actual_trading_confirmation":True,
            "session_calendar_independently_verified":False,"http_request_attempts":0,
            "production_neon_writes":0,"line_messages_sent":0,"new_predictions_issued":0,
            "model_release":"BLOCKED","trade_authorized":False,"scheduler_enabled":False}

def ensure_tail(root):
    p=root/TAIL_NAME
    if not os.path.lexists(p):
        with p.open("xb") as f:
            f.write(TAIL)
    if _is_reparse(p) or read_bounded(p,1024)!=TAIL:
        raise ValueError("SECOND_TAIL_DRIFT")

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--root",type=Path,default=Path.home()/"TwStockPrivate")
    p.add_argument("--vault",type=Path)
    p.add_argument("--execute",action="store_true")
    a=p.parse_args()
    vault=a.vault or default_vault(os.environ)
    status,args=plan(a.root,vault,datetime.now(timezone.utc))
    print("SECOND SESSION:",status,flush=True)
    if status in ("SECOND_MARKER_EXISTS_REVIEW_REQUIRED","SECOND_EXISTING_ATTEMPT_PRESERVED"):
        return 0
    if a.execute and not args:
        return 0
    if not a.execute:
        from scripts.twse_archive_key_vault import load_archive_key_hex
        key=load_archive_key_hex(vault)
        try:
            secret=secret_from_key(key)
        finally:
            del key
        try:
            result=preflight(a.root,secret)
        finally:
            del secret
        print(json.dumps(result,indent=2,allow_nan=False))
        return 0
    ensure_tail(a.root)
    status,args=plan(a.root,vault,datetime.now(timezone.utc))
    if not args:
        print("SECOND SESSION:",status,flush=True)
        return 0
    # Child authenticates the exact parent and verifies dated source bodies before scoring.
    return subprocess.run([sys.executable,*args],cwd=Path(__file__).resolve().parents[1],
                          env=child_env(os.environ),check=False).returncode

if __name__=="__main__":
    raise SystemExit(main())
