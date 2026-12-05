"""V113H.3 one-date restartable, research-only daily orchestrator.

Default is pinned offline preflight. Explicit run is time-gated Dec 7 only.
A fixed private workspace prevents duplicate downloads/publication. A surviving
lock or incomplete stage requires human review; never delete it automatically.
No scheduler installation, credential storage, trades, LINE or Neon writes.
"""
import argparse
from contextlib import contextmanager
from datetime import datetime,timezone
import json
from pathlib import Path
import shutil
from scripts import v113h2_ledger_continuation as l

r=l.r;h=r.h;v=r.v;require=r.require
DAY=r.DAY
PREFLIGHT_SHA="b591261eaa942dbe1c2e39463d0a7c4bc63c2d3c1a7c6be631702104c4b326cd"
NAMES={
    "intake":"v113h-intake-preflight-20261205-140849-030.json",
    "sources":"v113d41-week-sources-20261205-054111-287",
    "features":"v113d52-week-features-20261205-110859-389.json",
    "inference":"v113d6-week-inference-20261205-112319-830.json",
    "artifact":"v113b-frozen-base15-20261205-043913-150.json",
    "checkpoint":"v113f-dec04-checkpoint-20261205-123253-559",
    "runner":"v113h1-runner-preflight-20261205-142509-269.json",
    "ledger":"v113g1-historical-ledger-20261205-133852-094.json",
    "registry":"v113e-settlement-registry-20261205-112703-004.json",
    "preflight":"v113h2-ledger-continuation-20261205-144021-075.json"}
WORK="v113h3-run-"+DAY
MIN_FREE=1024**3

def safe_dir(p):
    require(p.is_dir() and not v.p._is_reparse(p) and not (p/".git").exists(),"PRIVATE_DIRECTORY")
    return p

def read(p,limit=16*1024*1024):
    return json.loads(h.w.read_bytes(p,limit).decode("utf-8-sig"))

def write(p,obj):
    raw=l.g.canonical(obj)
    require(len(raw)<=16*1024*1024,"REPORT_LIMIT")
    l.a.e.t.write_once(p,raw)

def paths(root):
    for q in (root,*root.parents):safe_dir(q)
    p={k:root/n for k,n in NAMES.items()}
    for k,q in p.items():
        if k in ("sources","checkpoint"):safe_dir(q)
        else:require(q.is_file() and not v.p._is_reparse(q),"PRIVATE_INPUT")
    return p

def preflight(root):
    p=paths(root)
    base=r.preflight(*(p[k] for k in ("intake","sources","features","inference","artifact","checkpoint")))
    old_runner=v.c.b.a.pinned(p["runner"],l.PARENT_SHA,1024*1024)
    prev=v.c.b.a.pinned(p["preflight"],PREFLIGHT_SHA,1024*1024)
    require(old_runner["status"]=="V113H1_SINGLE_SESSION_PREFLIGHT_COMPLETE"
        and all(old_runner[k]==val for k,val in base.items())
        and prev["status"]=="V113H2_LEDGER_CONTINUATION_PREFLIGHT_COMPLETE"
        and prev["parent_runner_sha256"]==l.PARENT_SHA
        and prev["parent_ledger_sha256"]==h.PARENT_SHA
        and prev["registry_sha256"]==l.b.p.REGISTRY_SHA
        and prev["baseline_exact_replay"] is True and prev["selected_paths"]==2856
        and prev["real_next_session_advanced"] is False and prev["model_release"]=="BLOCKED",
        "PREFLIGHT_PARENT")
    reg=v.c.b.a.pinned(p["registry"],l.b.p.REGISTRY_SHA,4*1024*1024)
    ledger=v.c.b.a.pinned(p["ledger"],h.PARENT_SHA,16*1024*1024)
    sources=l.a.load_week(p["sources"]);old=l.baseline(reg,ledger,sources)
    return p,base,reg,sources,old

@contextmanager
def lock(root):
    q=root/(WORK+".lock")
    # Never steal stale locks or write into an existing lock directory.
    q.mkdir(exist_ok=False)
    try:yield
    finally:q.rmdir()

def directory_stage(folder,produce,verify):
    if not folder.exists() and not folder.is_symlink():
        produce(folder)
    safe_dir(folder)
    require((folder/"report.json").is_file() and not v.p._is_reparse(folder/"report.json"),
        "INCOMPLETE_STAGE_REVIEW")
    return verify(folder)

def file_stage(path,expected):
    if not path.exists() and not path.is_symlink():write(path,expected)
    require(read(path)==expected,"STAGE_REPLAY_DRIFT")
    return r.f.file_sha(path)

def check_stage_order(work):
    names=("sources","state","ledger.json","report.json")
    present=[(work/n).exists() or (work/n).is_symlink() for n in names]
    require(present==sorted(present,reverse=True),"MISSING_EARLIER_STAGE_REVIEW")
    for n,exists in zip(names,present,strict=True):
        if exists:
            q=work/n
            require(not v.p._is_reparse(q),"STAGE_PATH_SCOPE")
            if n in ("sources","state"):safe_dir(q)
            else:require(q.is_file(),"STAGE_FILE_SCOPE")

def capture_stage(work,now):
    def produce(q):
        entries,n=h.capture(q,DAY)
        complete=all(z["status"] in h.a.r.GOOD for z in entries)
        if complete:h.decode(DAY,q,entries)
        write(q/"report.json",h.report(DAY,entries,n,"EXPLICIT_DATED_CAPTURE",complete))
    def verify(q):
        pin=r.f.file_sha(q/"report.json")
        return pin,r.load_capture(q,pin,now())
    return directory_stage(work/"sources",produce,verify)

def state_stage(work,p,secret,source,pin):
    def produce(q):
        _,models=v.load(p["artifact"])
        state=r.x.load_checkpoint(p["checkpoint"],secret)
        nxt,groups,scores,counts=r.transition(state,source,models)
        marker=r.publish(q,secret,nxt,groups,scores,pin)
        write(q/"report.json",marker)
    def verify(q):
        marker=read(q/"report.json",1024*1024)
        require(marker["kind"]=="V113H1_DATED_RESEARCH_ONLY"
            and marker["synthetic_only"] is False
            and marker["proof"]["source_capture_sha256"]==pin
            and marker["proof"]["parent_marker_sha256"]==r.x.MARKER_SHA
            and marker["proof"]["artifact_sha256"]==v.ARTIFACT_SHA,"STATE_PARENT_BINDING")
        state,groups,scores=r.verify(q,secret,marker)
        n=sum(g["joined_feature_rows"] for g in groups)
        count=sum(len(rows) for z in scores for rows in z["scores"].values())
        require(n>0 and count==2*n,"STATE_SCORE_COUNTS")
        return r.f.file_sha(q/"report.json"),n,count
    return directory_stage(work/"state",produce,verify)

def common(base):
    return {**base,"candidate_date":DAY,"parent_ledger_preflight_sha256":PREFLIGHT_SHA,
        "frozen_artifact_sha256":v.ARTIFACT_SHA,"research_windows":20,"selected_paths":2856,
        "fixed_workspace":WORK,"minimum_free_bytes":MIN_FREE,
        "no_automatic_retry":True,"no_automatic_stale_lock_removal":True,
        "independent_calendar_verified":False,"corporate_action_coverage_verified":False,
        "eligible_roster_verified":False,"execution_verified":False,
        "real_cash_ledger_verified":False,"live_scheduler_enabled":False,
        "prospective_protocol_activated":False,"profitability_verified":False,
        **{k:0 for k in r.d.ZERO},"actual_fills":0,"settled_paths":0,
        "trade_authorized":False,"model_release":"BLOCKED"}

def run(root,vault,*,now=lambda:datetime.now(timezone.utc)):
    h.gate(DAY,now())
    p,base,reg,sources,old=preflight(root)
    require(shutil.disk_usage(root).free>MIN_FREE,"FREE_SPACE")
    with lock(root):
        work=root/WORK
        work.mkdir(exist_ok=True);safe_dir(work)
        check_stage_order(work)
        # A prior incomplete or tampered stage never triggers a replacement.
        pin,source=capture_stage(work,now)
        from scripts.twse_archive_key_vault import load_archive_key_hex
        key=load_archive_key_hex(vault)
        try:secret=r.seed.secret_from_key(key)
        finally:del key
        try:state_pin,n,count=state_stage(work,p,secret,source,pin)
        finally:del secret
        require(r.load_capture(work/"sources",pin,now())==source,"CAPTURE_DRIFT")
        windows=l.advance(reg,old,sources,source)
        ledger={"kind":"V113H3_DATED_LEDGER_RESEARCH_ONLY","date":DAY,
            "source_capture_sha256":pin,"parent_ledger_sha256":h.PARENT_SHA,
            "windows":windows,"windows_sha256":l.g.digest(windows),
            "actual_fills":0,"settled_paths":0,"model_release":"BLOCKED"}
        ledger_pin=file_stage(work/"ledger.json",ledger)
        result={**common(base),"status":"V113H3_DATED_RESEARCH_BUNDLE_COMPLETE",
            "real_next_session_advanced":True,"source_capture_sha256":pin,
            "state_marker_sha256":state_pin,"ledger_sha256":ledger_pin,
            "new_research_feature_rows":n,"new_research_score_rows":count,
            "quote_liquidation_complete_windows":sum(w["quote_liquidation_complete"] for w in windows),
            "authenticated_checkpoint_readback":True,"bundle_complete":True,
            "http_requests":None,"capture_original_request_attempts":9}
        # Aggregate HTTP attempts are not claimed zero on a real run; original
        # capture receipt binds nine attempts even when read on restart.
        file_stage(work/"report.json",result)
        return result,work/"report.json"

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root",type=Path,required=True)
    parser.add_argument("--output",type=Path)
    parser.add_argument("--run-candidate",action="store_true")
    parser.add_argument("--vault",type=Path)
    x=parser.parse_args();root=x.root.absolute()
    require(bool(x.run_candidate)==bool(x.vault)
        and bool(x.output)!=bool(x.run_candidate),"RUN_MODE")
    if x.run_candidate:
        result,target=run(root,x.vault)
    else:
        target=x.output.absolute()
        require(target.parent==root and target.suffix==".json"
            and not target.exists() and not target.is_symlink(),"OUTPUT_SCOPE")
        _,base,_,_,_=preflight(root)
        result={**common(base),"status":"V113H3_ORCHESTRATOR_PREFLIGHT_COMPLETE",
            "real_next_session_advanced":False,"bundle_complete":False,
            "new_research_feature_rows":0,"new_research_score_rows":0,
            "quote_liquidation_complete_windows":0,"authenticated_checkpoint_readback":False,
            "workspace_created":False}
        write(target,result)
    print(json.dumps({**result,"report_sha256":r.f.file_sha(target)},indent=2,allow_nan=False))
    print(target)

if __name__=="__main__":main()
