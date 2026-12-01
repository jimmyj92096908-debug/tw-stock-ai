"""Owner-invoked, one-shot Dec 1 institutional recovery entry; never a scheduler."""
import argparse
from datetime import datetime,timezone,timedelta
import json
import os
from pathlib import Path
import subprocess
import sys
from scripts.v51_offline_launch import SEED,CHIP,MANIFEST,CALENDAR,default_vault,child_env

TW=timezone(timedelta(hours=8))
DAY="2026-12-01"
OUTPUT="v51-daily-recovery-20261201-evening.json"
STATE="v51-chip-state-20261201-evening.v51seed"
MARKER="v51-daily-complete-20261201-evening.v51seed"

def plan(root,vault,now):
    root=Path(root)
    local=now.astimezone(TW)
    if local.date().isoformat()!=DAY or (local.hour,local.minute)<(20,30):
        return "OUTSIDE_RETRY_WINDOW",[]
    markers=list(root.glob("v51-daily-complete-20261201-*.v51seed"))
    if markers:
        return "MARKER_EXISTS_VERIFY_OFFLINE",[]
    output=root/OUTPUT
    if os.path.lexists(output):
        return "EXISTING_REPORT_NO_RETRY",[]
    if any(os.path.lexists(p) for p in (output.with_suffix(""),root/STATE,root/MARKER)):
        return "INCOMPLETE_ATTEMPT_PRESERVED",[]
    if not root.is_dir() or not Path(vault).is_file() or not (root/CALENDAR).is_dir() or any(not (root/n).is_file() for n in (SEED,CHIP,MANIFEST)):
        return "REQUIRED_INPUT_MISSING",[]
    return "READY",["-X","utf8","-B","-m","scripts.v51_daily_partial_recovery",
        "--root",str(root),"--vault",str(vault),"--calendar-supplement",str(root/CALENDAR),
        "--seed-report",str(root/SEED),"--chip-report",str(root/CHIP),"--manifest",str(root/MANIFEST),
        "--output",str(output),"--next-chip-state",str(root/STATE),"--completion-marker",str(root/MARKER),
        "--retry-institutional"]

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--root",type=Path,default=Path.home()/"TwStockPrivate")
    p.add_argument("--vault",type=Path)
    p.add_argument("--execute",action="store_true")
    a=p.parse_args()
    status,args=plan(a.root,a.vault or default_vault(os.environ),datetime.now(timezone.utc))
    print("EVENING RECOVERY:",status,flush=True)
    if status!="READY" or not a.execute:
        return 0
    # Existing recovery exclusively creates its source directory before requesting.
    return subprocess.run([sys.executable,*args],cwd=Path(__file__).resolve().parents[1],
                          env=child_env(os.environ),check=False).returncode

if __name__=="__main__":
    raise SystemExit(main())
