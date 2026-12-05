"""V113H.9 read-only daily schedule and local health monitor.

No network, vault, scheduler installation, order or production access.
Hash checks are integrity diagnostics, not independent timestamp/authentication.
A future unattended runner must independently unlock and authenticate H8 state.
"""
import argparse
from datetime import datetime,time,timezone
import json
from pathlib import Path
import shutil
from scripts import v113h8_daily_bundle as b

h=b.h;o=b.o;v=b.v;f=b.f;require=b.require
PARENT_NAME="v113h8-daily-bundle-20261205-161704-296.json"
PARENT_SHA="ffa083aa810848f9f59411fc24003df55d606c31d6348e690e9e4736aca21a54"
START=time(20,5)
KEYS=("capture","state","historical_ledger","signal_ledger")

def schedule():
    return [{"date":day,"scheduled_local_time":day+"T20:05:00+08:00",
        "mode":"READ_ONLY_MONITOR","research_run_authorized":False} for day in h.c.schedule()]

def present(p):
    try:p.lstat();return True
    except FileNotFoundError:return False

def safe_file(path,root):
    require(path.is_relative_to(root),"FILE_SCOPE")
    for q in path.parents:
        o.safe_dir(q)
        if q==root:break
    require(path.is_file() and not v.p._is_reparse(path),"FILE_SCOPE")
    return path

def parent(root):
    p=v.c.b.a.pinned(safe_file(root/PARENT_NAME,root),PARENT_SHA,1024*1024)
    require(p["status"]=="V113H8_DAILY_BUNDLE_PREFLIGHT_COMPLETE"
        and p["synthetic_frozen_model_replay"] is True
        and p["historical_inference_exact_replay"] is True
        and p["bundle_complete"] is False and p["live_scheduler_enabled"] is False
        and p["model_release"]=="BLOCKED","PARENT_SCOPE")
    return p

def progress(root,now,*,free_bytes=None):
    require(isinstance(now,datetime) and now.utcoffset() is not None,"CLOCK_SCOPE")
    for q in (root,*root.parents):o.safe_dir(q)
    local=now.astimezone(h.intake.w.TW)
    dates=h.c.schedule()
    due=[x for x in dates if x<local.date().isoformat() or
        x==local.date().isoformat() and local.time()>=START]
    free=shutil.disk_usage(root).free if free_bytes is None else free_bytes
    require(type(free) is int and free>=0,"FREE_SPACE_SCOPE")
    locks=[name for name in (b.WORK,h.WORK,o.WORK) if present(root/(name+".lock"))]
    legacy=present(root/o.WORK)
    common={"checked_at_taipei":local.isoformat(),"due_sessions":len(due),
        "scheduled_sessions":len(dates),"free_bytes":free,"minimum_free_bytes":o.MIN_FREE,
        "locks_present":locks,"legacy_workspace_present":legacy,"read_only":True,
        "authenticated_checkpoint_verified":False,"live_scheduler_enabled":False,
        "research_run_authorized":False,"trade_authorized":False,"model_release":"BLOCKED"}
    def result(status,done=(),next_date=None,stages=None):
        return {**common,"status":status,"completed_marker_sessions":len(done),
            "latest_marker_date":done[-1] if done else None,"next_scheduled_date":next_date,
            "next_date_stage_presence":stages}
    if locks:return result("LOCK_PRESENT_REVIEW")
    if legacy:return result("LEGACY_WORKSPACE_REVIEW")
    work=root/b.WORK;names=[]
    if present(work):
        o.safe_dir(work);names=sorted(q.name for q in work.iterdir())
    require(names==[day+".json" for day in dates[:len(names)]],"BUNDLE_DATE_GAP")
    done=dates[:len(names)]
    require(all(day<=local.date().isoformat() for day in done),"FUTURE_BUNDLE")
    prev=b.PARENT_SHA
    for day in done:
        path=safe_file(work/(day+".json"),root)
        r=o.read(path)
        require(r["date"]==day and r["parent_bundle_sha256"]==prev
            and r["status"]=="V113H8_DATED_RESEARCH_BUNDLE_COMPLETE"
            and r["bundle_complete"] is True and r["trade_authorized"] is False
            and r["model_release"]=="BLOCKED","BUNDLE_PARENT")
        require(set(r["stage_pins"])==set(KEYS),"STAGE_PIN_SCOPE")
        for path,k in zip(b.stage_paths(root,day),KEYS,strict=True):
            require(f.file_sha(safe_file(path,root))==r["stage_pins"][k],"STAGE_PIN_DRIFT")
        prev=f.file_sha(work/(day+".json"))
    next_date=dates[len(done)] if len(done)<len(dates) else None
    # Reject future stage directories/files or gaps; allow only the next
    # unfinished date to have intermediate data, never silently repair it.
    for name,extension in ((h.WORK,""),(b.l.WORK,".json"),(b.s.WORK,".json")):
        q=root/name
        seen=[]
        if present(q):
            o.safe_dir(q);seen=sorted(z.name for z in q.iterdir())
        allowed=[z+extension for z in dates[:min(len(done)+1,len(dates))]]
        require(seen==allowed[:len(seen)] and len(seen)>=len(done),"STAGE_DATE_GAP")
        for item in seen:
            path=q/item
            if extension:safe_file(path,root)
            else:o.safe_dir(path)
    if next_date is None:return result("CALENDAR_COMPLETE_REVIEW_NEXT_YEAR",done)
    stages={k:present(p) for k,p in zip(KEYS,b.stage_paths(root,next_date),strict=True)}
    occupied=present(root/h.WORK/next_date) or any(stages.values())
    if occupied:
        return result("PARTIAL_OR_UNPUBLISHED_DAY_REVIEW",done,next_date,stages)
    if free<=o.MIN_FREE:return result("LOW_DISK_REVIEW",done,next_date,stages)
    if next_date in due:
        status="DUE_MANUAL_RESEARCH_RUN" if next_date==local.date().isoformat() else "MISSED_SESSION_REVIEW"
    else:status="WAITING_SCHEDULE"
    return result(status,done,next_date,stages)

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--root",type=Path,required=True)
    group=p.add_mutually_exclusive_group(required=True)
    group.add_argument("--monitor",action="store_true")
    group.add_argument("--output",type=Path)
    z=p.parse_args();root=z.root.absolute()
    for q in (root,*root.parents):o.safe_dir(q)
    parent(root)
    now=datetime.now(timezone.utc)
    if z.monitor:
        try:r=progress(root,now)
        except (ValueError,KeyError,TypeError,OSError):
            r={"status":"INTEGRITY_REVIEW","read_only":True,"trade_authorized":False,"model_release":"BLOCKED"}
        print(json.dumps(r,indent=2,allow_nan=False))
        return 0 if r["status"]=="WAITING_SCHEDULE" else 2
    out=z.output.absolute()
    require(out.parent==root and out.suffix==".json" and not present(out),"OUTPUT_SCOPE")
    _,base,_,_,_,models,synthetic=b.preflight(root)
    plans=schedule()
    require(len(plans)==18,"PLAN_COUNT")
    report={**base,**synthetic,"status":"V113H9_SCHEDULE_MONITOR_PREFLIGHT_COMPLETE",
        "parent_sha256":PARENT_SHA,"schedule":plans,"schedule_sha256":v.a.digest(plans),
        "scheduled_sessions":18,"monitor_read_only":True,"monitor_requires_vault":False,
        "scheduler_installed":False,"live_scheduler_enabled":False,"real_vaults_opened":0,
        "profitability_verified":False,"prospective_protocol_activated":False,
        **{k:0 for k in h.d.ZERO},"trade_authorized":False,"model_release":"BLOCKED"}
    o.write(out,report)
    print(json.dumps({**report,"report_sha256":f.file_sha(out)},indent=2,allow_nan=False));print(out)
    return 0

if __name__=="__main__":raise SystemExit(main())
