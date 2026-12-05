"""V113H.5 calendar-scoped, one-session research continuation.

Explicit dated run, previous complete state mandatory. No actual trade or
prospective certification, no scheduler, no settlement. Date-scoped workspaces
are append-only; a partial stage requires review, never automatic replacement.
"""
import argparse
from contextlib import contextmanager
from datetime import datetime,timezone
import json
from pathlib import Path
import re
import shutil
from scripts import v113h5_calendar_source_intake as intake
from scripts import v113h4_calendar_chain as c

o=c.o;r=c.r;x=r.x;f=r.f;d=r.d;daily=r.daily;seed=r.seed;v=r.v;require=r.require
PARENT_NAME="v113h4-calendar-chain-20261205-151253-882.json"
PARENT_SHA="8430fa5033511c553a6c551344664d1e2fae12f2a02b6adae5627a7b0f1b5eab"
WORK="v113h5-daily-chain"

def score(groups,models,day,lag):
    require([g["market"] for g in groups]==list(x.a.MARKETS),"GROUP_MARKETS")
    out=[]
    for g in groups:
        rows=g["rows"]
        require(g["date"]==day==c.next_day(lag) and g["chip_source_date"]==lag
            and g["joined_feature_rows"]==len(rows)<=min(g["technical_rows"],g["normalized_prior_chip_rows"])
            and g["feature_sha256"]==v.a.digest(rows)
            and all(set(z)=={"stock_id","features"} and len(z["features"])==15
                and all(type(y) in (int,float) for y in z["features"]) for z in rows),"GROUP_SCOPE")
        out.append({"market":g["market"],"date":day,"chip_source_date":lag,
            **d.score_matrix([z["stock_id"] for z in rows],[z["features"] for z in rows],models)})
    return out

def transition(state,source,models,day,*,minimum=500):
    cal,records,chip,queue=state
    require(day==c.next_day(cal[-1]),"PARENT_DATE")
    groups,nr,nc,nq,counts=x.advance_candidate(cal,records,chip,queue,source,day,cal+[day],minimum=minimum)
    scores=score(groups,models,day,cal[-1])
    n=sum(z["joined_feature_rows"] for z in groups)
    require(sum(len(rows) for z in scores for rows in z["scores"].values())==2*n,"SCORE_CONSERVATION")
    return (cal+[day],nr,nc,nq),groups,scores,counts

def publish(dest,secret,state,groups,scores,capture_pin,parent,*,synthetic=False):
    cal,records,chip,queue=state
    day=cal[-1]
    require(day==c.next_day(cal[-2]) and records and chip and queue,"STATE_SCOPE")
    require(all(isinstance(z,str) and re.fullmatch("[0-9a-f]{64}",z) for z in (capture_pin,parent)),"CHAIN_PIN")
    kind="V113H5_TEST_ONLY" if synthetic else "V113H5_DATED_RESEARCH_ONLY"
    packed=[daily.pack_state(r) for r in records]
    proof={"signal_date":day,"kind":kind,"research_only":True,
        "parent_marker_sha256":parent,"source_capture_sha256":capture_pin,
        "artifact_sha256":v.ARTIFACT_SHA,"calendar_sha256":daily.digest(cal),
        "technical_extension_rows":len(records),
        "technical_extension_sha256":daily.digest([[r["market"],r["stock_id"],day,r["technical"]] for r in records]),
        "chip_sha256":daily.digest(chip),"queue_sha256":daily.digest(queue),
        "groups_sha256":daily.digest(groups),"scores_sha256":daily.digest(scores)}
    dest.mkdir(exist_ok=False)
    tech=dest/"technical.v51seed";inst=dest/"institutional.v51seed"
    footer=seed.publish(tech,secret,cal,packed,proof,expected_signal=day)
    payload={"kind":kind,"proof":proof,"calendar":cal,"chip":chip,"queue":queue,
        "groups":groups,"scores":scores,"seed_records_sha256":footer["seed_records_sha256"]}
    sha=daily.seal(inst,secret,payload)
    marker={"kind":kind,"date":day,"proof":proof,"technical_records":len(records),
        "normalized_chip_rows":len(chip),"queue_rows":len(queue),
        "technical_bytes":tech.stat().st_size,"technical_sha256":f.file_sha(tech),
        "institutional_bytes":inst.stat().st_size,"institutional_sha256":sha,
        "seed_records_sha256":footer["seed_records_sha256"],"synthetic_only":synthetic,"trade_authorized":False,"model_release":"BLOCKED"}
    require(verify(dest,secret,marker,parent,capture_pin,synthetic=synthetic)==(state,groups,scores),"NEW_CHECKPOINT_PARITY")
    return marker

def verify(dest,secret,marker,parent,capture_pin,*,synthetic=False):
    tech=dest/"technical.v51seed";inst=dest/"institutional.v51seed"
    x.checked_file(tech,marker["technical_bytes"],marker["technical_sha256"])
    x.checked_file(inst,marker["institutional_bytes"],marker["institutional_sha256"])
    p=daily.open_state(daily.read_bounded(inst,daily.MAX_STATE+100),secret)
    proof=marker["proof"]
    require(marker["kind"]==("V113H5_TEST_ONLY" if synthetic else "V113H5_DATED_RESEARCH_ONLY")
        and marker["synthetic_only"] is synthetic and proof["parent_marker_sha256"]==parent
        and proof["source_capture_sha256"]==capture_pin and proof["artifact_sha256"]==v.ARTIFACT_SHA
        and proof["research_only"] is True and marker["model_release"]=="BLOCKED"
        and marker["trade_authorized"] is False,"CHAIN_SCOPE")
    require(p["kind"]==marker["kind"]==proof["kind"] and p["proof"]==proof
        and p["seed_records_sha256"]==marker["seed_records_sha256"],"NEW_BINDING")
    cal,chip,queue,groups,scores=(p[k] for k in ("calendar","chip","queue","groups","scores"))
    require(cal[-1]==marker["date"]==proof["signal_date"]==c.next_day(cal[-2])
        and all(daily.digest(z)==proof[k] for k,z in (
            ("calendar_sha256",cal),("chip_sha256",chip),("queue_sha256",queue),
            ("groups_sha256",groups),("scores_sha256",scores)))
        and len(chip)==marker["normalized_chip_rows"] and len(queue)==marker["queue_rows"],"NEW_STATE_PROOF")
    records=[]
    footer=seed.readback(tech,secret,cal,proof,expected_signal=cal[-1],on_record=records.append)
    require(footer["seed_records_sha256"]==marker["seed_records_sha256"]
        and footer["records"]==marker["technical_records"]==len(records)
        and x.a.queue.normalized_next([daily.pack_state(r) for r in records],f.queue_sums(queue),cal[-1])==chip,
        "NEW_STATE_RESUME")
    x.checked_file(tech,marker["technical_bytes"],marker["technical_sha256"])
    x.checked_file(inst,marker["institutional_bytes"],marker["institutional_sha256"])
    return (cal,records,chip,queue),groups,scores


def preflight(root):
    for q in (root,*root.parents):o.safe_dir(q)
    prior=v.c.b.a.pinned(root/PARENT_NAME,PARENT_SHA,1024*1024)
    require(prior["status"]=="V113H4_CALENDAR_CHAIN_PREFLIGHT_COMPLETE"
        and prior["scheduled_sessions"]==c.schedule()
        and prior["all_checkpoints_reverified"] is True
        and prior["synthetic_only"] is True and prior["model_release"]=="BLOCKED","PARENT_SCOPE")
    p,base,_,_,_=o.preflight(root)
    sources=intake.a.load_week(p["sources"])
    saved=v.c.b.a.pinned(p["intake"],r.INTAKE_SHA,1024*1024)
    require(intake.decode(c.ASOF,p["sources"],saved["entries"])==sources[c.ASOF],
        "CALENDAR_INTAKE_REPLAY")
    plans=[{"date":day,"jobs":[{"market":m,"kind":k,"source":url,"params":params}
        for (_,m,k),(url,params) in intake.plan(day).items()]} for day in c.schedule()]
    require(len(plans)==18 and all(len(z["jobs"])==9 for z in plans),"PLAN_COUNT")
    return p,base,plans

@contextmanager
def lock(root):
    q=root/(WORK+".lock");q.mkdir(exist_ok=False)
    try:yield
    finally:q.rmdir()

def workspace_days(work):
    o.safe_dir(work)
    names=sorted(z.name for z in work.iterdir())
    require(names==c.schedule()[:len(names)],"WORKSPACE_DATE_GAP")
    for day in names:
        q=work/day;o.safe_dir(q)
        children={z.name for z in q.iterdir()}
        require(children<= {"sources","state"} and ("state" not in children or "sources" in children),"WORKSPACE_STAGE_GAP")
        for name in children:o.safe_dir(q/name)
    return names

def reopen(daydir,secret,parent,day,now):
    o.safe_dir(daydir);o.safe_dir(daydir/"sources");o.safe_dir(daydir/"state")
    source_pin=f.file_sha(daydir/"sources"/"report.json")
    source=intake.load(daydir/"sources",source_pin,day,now)
    path=daydir/"state"/"report.json"
    marker=o.read(path,1024*1024);pin=f.file_sha(path)
    require(marker["date"]==day,"CHAIN_DATE")
    result=verify(daydir/"state",secret,marker,parent,source_pin)
    require(f.file_sha(path)==pin,"CHAIN_MARKER_DRIFT")
    return pin,source_pin,source,result

def advance_one(root,p,secret,models,day,now):
    require(day in c.schedule(),"DATE_SCOPE")
    idx=c.schedule().index(day);lag=[c.ASOF,*c.schedule()][idx]
    c.gate(lag,day,now())
    require(shutil.disk_usage(root).free>o.MIN_FREE,"FREE_SPACE")
    with lock(root):
        # Never recapture a date already owned by the older one-date runner.
        require(not any((root/n).exists() or (root/n).is_symlink()
            for n in (o.WORK,o.WORK+".lock")),"LEGACY_WORKSPACE_REVIEW")
        state=x.load_checkpoint(p["checkpoint"],secret);parent=x.MARKER_SHA
        work=root/WORK
        if not work.exists():work.mkdir(exist_ok=False)
        names=workspace_days(work)
        require(len(names) in (idx,idx+1),"REQUESTED_DATE_NOT_NEXT_OR_LATEST")
        for prior in names[:idx]:
            pin,_,_,(nxt,groups,scores)=reopen(work/prior,secret,parent,prior,now())
            require(nxt[0]==state[0]+[prior] and scores==score(groups,models,prior,state[0][-1]),"PARENT_CHAIN_REPLAY")
            state=nxt;parent=pin
        require(state[0][-1]==lag,"PARENT_DATE")
        daydir=work/day
        daydir.mkdir(exist_ok=True);o.safe_dir(daydir)
        source_pin,source=intake.stage(daydir,day,now)
        nxt,groups,scores,counts=transition(state,source,models,day)
        def produce(q):
            marker=publish(q,secret,nxt,groups,scores,source_pin,parent)
            o.write(q/"report.json",marker)
        def check(q):
            pin,cap,body,got=reopen(daydir,secret,parent,day,now())
            require(cap==source_pin and body==source and got==(nxt,groups,scores),"DATED_REPLAY_DRIFT")
            return pin
        pin=o.directory_stage(daydir/"state",produce,check)
        return {"date":day,"parent_marker_sha256":parent,"source_capture_sha256":source_pin,
            "state_marker_sha256":pin,"new_research_feature_rows":sum(g["joined_feature_rows"] for g in groups),
            "new_research_score_rows":sum(len(z) for g in scores for z in g["scores"].values()),
            "extension_counts":counts,"authenticated_checkpoint_readback":True,
            "chain_sessions":idx+1,"real_next_session_advanced":True,
            "original_capture_attempts":9,"http_requests":None}

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--root",type=Path,required=True)
    p.add_argument("--output",type=Path)
    p.add_argument("--day")
    p.add_argument("--vault",type=Path)
    p.add_argument("--advance",action="store_true")
    z=p.parse_args();root=z.root.absolute()
    require(bool(z.advance)==bool(z.day)==bool(z.vault) and bool(z.output)!=bool(z.advance),"MODE")
    now=lambda:datetime.now(timezone.utc)
    if z.advance:
        require(z.day in c.schedule(),"DATE_SCOPE")
        intake.gate(z.day,now())
    paths,base,plans=preflight(root)
    common={**base,"parent_calendar_report_sha256":PARENT_SHA,"artifact_sha256":v.ARTIFACT_SHA,
        "scheduled_sessions":len(plans),"planned_source_jobs":sum(len(z["jobs"]) for z in plans),
        "calendar_scope_end":c.END,"historical_intake_exact_replay":True,
        "fixed_chain_workspace":WORK,"no_automatic_retry":True,
        "actual_session_calendar_verified":False,"corporate_action_coverage_verified":False,
        "eligible_roster_verified":False,"real_cash_ledger_verified":False,"ledger_advanced":False,
        "live_scheduler_enabled":False,"prospective_protocol_activated":False,"profitability_verified":False,
        **{k:0 for k in d.ZERO},"trade_authorized":False,"model_release":"BLOCKED"}
    if z.advance:
        _,models=v.load(paths["artifact"])
        from scripts.twse_archive_key_vault import load_archive_key_hex
        key=load_archive_key_hex(z.vault)
        try:secret=seed.secret_from_key(key)
        finally:del key
        try:result=advance_one(root,paths,secret,models,z.day,now)
        finally:del secret
        report={**common,**result,"status":"V113H5_DATED_RESEARCH_STATE_COMPLETE","real_vaults_opened":1}
    else:
        out=z.output.absolute()
        require(out.parent==root and out.suffix==".json" and not out.exists() and not out.is_symlink(),"OUTPUT_SCOPE")
        report={**common,"status":"V113H5_CALENDAR_INTAKE_PREFLIGHT_COMPLETE","plans":plans,
            "plans_sha256":v.a.digest(plans),"real_next_session_advanced":False,
            "real_vaults_opened":0,"new_research_feature_rows":0,"new_research_score_rows":0,
            "authenticated_checkpoint_readback":False}
        o.write(out,report)
        print("REPORT",out,f.file_sha(out))
    print(json.dumps({k:z for k,z in report.items() if k!="plans"},indent=2,allow_nan=False))

if __name__=="__main__":main()
