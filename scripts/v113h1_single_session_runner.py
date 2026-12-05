"""V113H.1: one-shot dated research continuation, never a trade release.

Default: offline verify pinned inputs and reproduce the last score cohort.
Explicit advance: after the candidate-date gate, consume a separate nine-source
capture, authenticate Dec 4 state, advance once, and encrypt new state/scores.
No requests, scheduling, settlement, current-roster or calendar certification.
"""
import argparse
from datetime import datetime,timezone
import json
from pathlib import Path
import re
import shutil
from scripts import v113h_daily_source_intake as h
from scripts import v113f1_checkpoint_resume as x

f=x.f;d=x.d;daily=x.daily;seed=x.seed;v=d.v;require=x.require
INTAKE_SHA="6f9f1cea8dde864ef7905e8de2db6b5323698ee1892942f95bb33f45f7e753a7"
INFERENCE_SHA="28edbd4762a2089ca55e4a8ab980a9146c31534b80bb2b1b5d6af2bff0f3252e"
DAY=h.DAY

def preflight(intake,sources,features,inference,artifact,checkpoint):
    r=v.c.b.a.pinned(intake,INTAKE_SHA,1024*1024)
    require(r==h.offline(sources),"INTAKE_REPLAY_DRIFT")
    marker=x.validate_marker(v.c.b.a.pinned(checkpoint/"report.json",x.MARKER_SHA,1024*1024))
    x.checked_file(checkpoint/"technical.v51seed",marker["technical_bytes"],x.TECH_SHA)
    x.checked_file(checkpoint/"institutional.v51seed",marker["institutional_bytes"],x.CHIP_SHA)
    saved=v.c.b.a.pinned(inference,INFERENCE_SHA,16*1024*1024)
    replay=d.run(features,artifact)
    require(replay==saved,"FROZEN_INFERENCE_REPLAY_DRIFT")
    require(replay["latest_cohort_rows"]==1414,"LATEST_COHORT")
    return {"verified_sources":9,"checkpoint_ciphertext_pins_verified":True,
        "historical_inference_exact_replay":True,"historical_feature_rows":7123,
        "historical_score_rows":14246,"latest_historical_cohort_rows":1414}

def load_capture(folder,pin,now):
    h.gate(DAY,now)
    require(isinstance(pin,str) and re.fullmatch("[0-9a-f]{64}",pin),"CAPTURE_PIN")
    r=v.c.b.a.pinned(folder/"report.json",pin,1024*1024)
    require(r["status"]=="V113H_DAILY_SOURCE_CANDIDATES_COMPLETE"
        and r["mode"]=="EXPLICIT_DATED_CAPTURE" and r["candidate_date"]==DAY
        and r["http_request_attempts"]==9 and r["verified_source_candidates"]==9
        and r==h.report(DAY,r["entries"],9,"EXPLICIT_DATED_CAPTURE",True),"CAPTURE_REPORT_SCOPE")
    for z in r["entries"]:
        stamp=datetime.fromisoformat(z["captured_at_utc"])
        h.gate(DAY,stamp)
        require(stamp<=now,"CAPTURE_FROM_FUTURE")
    result=h.decode(DAY,folder,r["entries"])
    require(f.file_sha(folder/"report.json")==pin,"CAPTURE_REPORT_CHANGED")
    return result

def score(groups,models,day,lag):
    require([g["market"] for g in groups]==list(x.a.MARKETS),"GROUP_MARKETS")
    out=[]
    for g in groups:
        rows=g["rows"]
        require(g["date"]==day==DAY and g["chip_source_date"]==lag==f.DAY
            and g["joined_feature_rows"]==len(rows)<=min(g["technical_rows"],g["normalized_prior_chip_rows"])
            and g["feature_sha256"]==v.a.digest(rows)
            and all(set(z)=={"stock_id","features"} and len(z["features"])==15
                and all(type(y) in (int,float) for y in z["features"]) for z in rows),"GROUP_SCOPE")
        out.append({"market":g["market"],"date":day,"chip_source_date":lag,
            **d.score_matrix([z["stock_id"] for z in rows],[z["features"] for z in rows],models)})
    return out

def transition(state,source,models,*,minimum=500):
    cal,records,chip,queue=state
    require(cal[-1]==f.DAY,"PARENT_DATE")
    groups,nr,nc,nq,counts=x.advance_candidate(cal,records,chip,queue,source,DAY,cal+[DAY],minimum=minimum)
    scores=score(groups,models,DAY,cal[-1])
    n=sum(z["joined_feature_rows"] for z in groups)
    require(sum(len(rows) for z in scores for rows in z["scores"].values())==2*n,"SCORE_CONSERVATION")
    return (cal+[DAY],nr,nc,nq),groups,scores,counts

def publish(dest,secret,state,groups,scores,capture_pin,*,synthetic=False):
    cal,records,chip,queue=state
    require(cal[-1]==DAY and cal[-2]==f.DAY and records and chip and queue,"STATE_SCOPE")
    kind="V113H1_TEST_ONLY" if synthetic else "V113H1_DATED_RESEARCH_ONLY"
    packed=[daily.pack_state(r) for r in records]
    proof={"signal_date":DAY,"kind":kind,"research_only":True,
        "parent_marker_sha256":x.MARKER_SHA,"source_capture_sha256":capture_pin,
        "artifact_sha256":v.ARTIFACT_SHA,"calendar_sha256":daily.digest(cal),
        "technical_extension_rows":len(records),
        "technical_extension_sha256":daily.digest([[r["market"],r["stock_id"],DAY,r["technical"]] for r in records]),
        "chip_sha256":daily.digest(chip),"queue_sha256":daily.digest(queue),
        "groups_sha256":daily.digest(groups),"scores_sha256":daily.digest(scores)}
    dest.mkdir(exist_ok=False)
    tech=dest/"technical.v51seed";inst=dest/"institutional.v51seed"
    footer=seed.publish(tech,secret,cal,packed,proof,expected_signal=DAY)
    payload={"kind":kind,"proof":proof,"calendar":cal,"chip":chip,"queue":queue,
        "groups":groups,"scores":scores,"seed_records_sha256":footer["seed_records_sha256"]}
    sha=daily.seal(inst,secret,payload)
    marker={"kind":kind,"date":DAY,"proof":proof,"technical_records":len(records),
        "normalized_chip_rows":len(chip),"queue_rows":len(queue),
        "technical_bytes":tech.stat().st_size,"technical_sha256":f.file_sha(tech),
        "institutional_bytes":inst.stat().st_size,"institutional_sha256":sha,
        "seed_records_sha256":footer["seed_records_sha256"],"synthetic_only":synthetic}
    require(verify(dest,secret,marker)==(state,groups,scores),"NEW_CHECKPOINT_PARITY")
    return marker

def verify(dest,secret,marker):
    tech=dest/"technical.v51seed";inst=dest/"institutional.v51seed"
    x.checked_file(tech,marker["technical_bytes"],marker["technical_sha256"])
    x.checked_file(inst,marker["institutional_bytes"],marker["institutional_sha256"])
    p=daily.open_state(daily.read_bounded(inst,daily.MAX_STATE+100),secret)
    proof=marker["proof"]
    require(p["kind"]==marker["kind"]==proof["kind"] and p["proof"]==proof
        and p["seed_records_sha256"]==marker["seed_records_sha256"],"NEW_BINDING")
    cal,chip,queue,groups,scores=(p[k] for k in ("calendar","chip","queue","groups","scores"))
    require(cal[-1]==marker["date"]==proof["signal_date"]==DAY and cal[-2]==f.DAY
        and all(daily.digest(z)==proof[k] for k,z in (
            ("calendar_sha256",cal),("chip_sha256",chip),("queue_sha256",queue),
            ("groups_sha256",groups),("scores_sha256",scores)))
        and len(chip)==marker["normalized_chip_rows"] and len(queue)==marker["queue_rows"],"NEW_STATE_PROOF")
    records=[]
    footer=seed.readback(tech,secret,cal,proof,expected_signal=DAY,on_record=records.append)
    require(footer["seed_records_sha256"]==marker["seed_records_sha256"]
        and footer["records"]==marker["technical_records"]==len(records)
        and x.a.queue.normalized_next([daily.pack_state(r) for r in records],f.queue_sums(queue),DAY)==chip,
        "NEW_STATE_RESUME")
    x.checked_file(tech,marker["technical_bytes"],marker["technical_sha256"])
    x.checked_file(inst,marker["institutional_bytes"],marker["institutional_sha256"])
    return (cal,records,chip,queue),groups,scores

def main():
    p=argparse.ArgumentParser(description=__doc__)
    for n in ("root","intake","sources","features","inference","artifact","checkpoint","output"):
        p.add_argument("--"+n,type=Path,required=True)
    p.add_argument("--daily-capture",type=Path);p.add_argument("--capture-sha");p.add_argument("--vault",type=Path)
    z=p.parse_args();root=z.root.absolute();out=z.output.absolute()
    paths=[getattr(z,n).absolute() for n in ("intake","sources","features","inference","artifact","checkpoint")]
    cap=z.daily_capture.absolute() if z.daily_capture else None
    dirs=[paths[1],paths[5]]+([cap] if cap else [])
    require(all(q.parent==root for q in paths+[out]+([cap] if cap else []))
        and not any(v.p._is_reparse(q) or not q.is_dir() or (q/".git").exists()
            for q in (root,*root.parents,*dirs))
        and not any(v.p._is_reparse(q) for q in paths)
        and not out.exists() and not out.is_symlink(),"PRIVATE_SCOPE")
    require((cap is not None)==bool(z.capture_sha)==bool(z.vault),"ADVANCE_ARGUMENTS")
    if cap:
        h.gate(DAY,datetime.now(timezone.utc))
        require(out.name.startswith("v113h1-daily-state-") and out.suffix!=".json"
            and shutil.disk_usage(root).free>1024**3,"ADVANCE_DESTINATION")
    else:require(out.suffix==".json","PREFLIGHT_DESTINATION")
    baseline=preflight(*paths)
    report={**baseline,"intake_sha256":INTAKE_SHA,"parent_marker_sha256":x.MARKER_SHA,
        "frozen_artifact_sha256":v.ARTIFACT_SHA,"candidate_date":DAY,
        "independent_calendar_verified":False,"eligible_roster_verified":False,
        "corporate_action_coverage_verified":False,"historical_availability_verified":False,
        "live_scheduler_enabled":False,"prospective_protocol_activated":False,
        "profitability_verified":False,"ledger_advanced":False,
        **{k:0 for k in d.ZERO},"trade_authorized":False,"model_release":"BLOCKED"}
    if cap:
        source=load_capture(cap,z.capture_sha,datetime.now(timezone.utc))
        _,models=v.load(paths[4])
        from scripts.twse_archive_key_vault import load_archive_key_hex
        key=load_archive_key_hex(z.vault)
        try:secret=seed.secret_from_key(key)
        finally:del key
        try:
            state=x.load_checkpoint(paths[5],secret)
            nxt,groups,scores,counts=transition(state,source,models)
            require(load_capture(cap,z.capture_sha,datetime.now(timezone.utc))==source,"CAPTURE_DRIFT")
            marker=publish(out,secret,nxt,groups,scores,z.capture_sha)
        finally:del secret
        report.update(status="V113H1_DATED_RESEARCH_CYCLE_COMPLETE",real_next_session_advanced=True,
            real_vaults_opened=1,new_research_feature_rows=sum(g["joined_feature_rows"] for g in groups),
            new_research_score_rows=sum(len(rows) for g in scores for rows in g["scores"].values()),
            source_capture_sha256=z.capture_sha,extension_counts=counts,
            authenticated_checkpoint_readback=True,checkpoint=marker)
        target=out/"report.json"
    else:
        report.update(status="V113H1_SINGLE_SESSION_PREFLIGHT_COMPLETE",real_next_session_advanced=False,
            real_vaults_opened=0,new_research_feature_rows=0,new_research_score_rows=0,
            authenticated_checkpoint_readback=False)
        target=out
    x.a.e.t.write_once(target,x.a.e.t.json_bytes(report))
    print(json.dumps({**report,"report_sha256":f.file_sha(target)},indent=2,allow_nan=False))
    print(target)

if __name__=="__main__":main()
