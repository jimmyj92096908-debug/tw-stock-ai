"""Launch the authenticated Dec 1 local dashboard with no database connection."""
import argparse
import os
from pathlib import Path
import subprocess
import sys
from scripts.v51_daily_increment_research import SIGNAL

SEED="v51-continuation-seed-20261201-132614658.json"
CHIP="v51-next-lagged-chip-20261201-133704919.json"
MANIFEST="v51-mops-candidate-freeze-20261201-101523546.json"
CALENDAR="v51-calendar-supplement-qz56in50"

def arguments(root,vault,*,check_only=False):
    root=Path(root)
    vault=Path(vault)
    if not root.is_dir() or not vault.is_file():
        raise ValueError("LAUNCH_PRIVATE_ROOT_OR_VAULT")
    for name in (SEED,CHIP,MANIFEST,"v51-fundamentals-"+SIGNAL+".v51seed"):
        if not (root/name).is_file():
            raise ValueError("LAUNCH_REQUIRED_FILE_MISSING: "+name)
    if not (root/CALENDAR).is_dir():
        raise ValueError("LAUNCH_CALENDAR_MISSING")
    markers=sorted(root.glob("v51-daily-complete-20261201-*.v51seed"))
    if len(markers)>1:
        raise ValueError("LAUNCH_MULTIPLE_MARKERS")
    if markers and not markers[0].is_file():
        raise ValueError("LAUNCH_INVALID_MARKER")
    mode=["--marker",str(markers[0])] if markers else ["--partial-research"]
    valuation=["--with-valuation"] if os.path.lexists(root/"v51-valuation-probe-20261201.json") else []
    operation=["--health-only"] if check_only else ["--enable-holdings-ledger"]
    return ["-X","utf8","-B","-m","scripts.v51_local_dashboard",*mode,*valuation,*operation,
            "--use-fundamentals-cache",
            "--root",str(root),"--vault",str(vault),
            "--calendar-supplement",str(root/CALENDAR),
            "--seed-report",str(root/SEED),"--chip-report",str(root/CHIP),
            "--manifest",str(root/MANIFEST)]

def child_env(env):
    out=dict(env)
    out.pop("DATABASE_URL",None)
    out["TWSE_KEY_GUI_PROMPT"]="1"
    return out

def default_vault(env):
    base=env.get("LOCALAPPDATA")
    if not base:
        raise ValueError("LAUNCH_LOCALAPPDATA_MISSING")
    p=Path(base)/"tw-stock-private"/"history.twsekey"
    return p if os.path.lexists(p) else Path(base)/"tw-stock-recovery-staging"/"history.twsekey"

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--root",type=Path,default=Path.home()/"TwStockPrivate")
    p.add_argument("--vault",type=Path)
    p.add_argument("--check-only",action="store_true")
    a=p.parse_args()
    try:
        args=arguments(a.root,a.vault or default_vault(os.environ),check_only=a.check_only)
    except (ValueError,OSError) as e:
        print("OFFLINE LAUNCH BLOCKED:",str(e),file=sys.stderr)
        return 1
    print("V51 OFFLINE LAUNCH; authenticated data date "+SIGNAL,flush=True)
    print("FULL MARKER MODE" if "--marker" in args else "PARTIAL RESEARCH MODE",flush=True)
    try:
        return subprocess.run([sys.executable,*args],cwd=Path(__file__).resolve().parents[1],
                              env=child_env(os.environ),check=False).returncode
    except KeyboardInterrupt:
        print("V51 LOCAL DASHBOARD STOPPED",flush=True)
        return 0

if __name__=="__main__":
    raise SystemExit(main())
