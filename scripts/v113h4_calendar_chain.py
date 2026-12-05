"""V113H.4 scheduled December sessions and multi-session authenticated research chain.

Calendar is transcribed from official annual schedules, not an actual-session
certificate; unexpected closures require review. CLI only exercises synthetic
data and ephemeral keys with the frozen model. No scheduler or HTTP requests.
"""
import argparse
from copy import deepcopy
from datetime import date,datetime,time,timedelta,timezone
import hashlib
import json
from pathlib import Path
import secrets
from tempfile import TemporaryDirectory
from scripts import v113h3_restartable_daily_orchestrator as o
from scripts import v113f2_daily_cycle_preflight as s

r=o.r;v=o.v;x=r.x;daily=r.daily;seed=r.seed;require=o.require
PARENT_SHA="36fd20b607aac40e992c4daef101b3f7828af46d53786644bfaa70ef15f5935b"
PARENT_NAME="v113h3-orchestrator-preflight-20261205-145537-463.json"
ASOF="2026-12-04"
END="2026-12-31"
CLOSED=("2026-12-25",)
CALENDAR_SOURCES={
    "twse":"https://www.twse.com.tw/holidaySchedule/holidaySchedule?queryYear=115&response=html",
    "tpex":"https://www.tpex.org.tw/storage/eb_data/11411/114007545811-1.pdf"}
KIND="V113H4_SYNTHETIC_CHAIN_ONLY"

def schedule():
    start=date.fromisoformat(ASOF)
    return [d.isoformat() for i in range(1,(date.fromisoformat(END)-start).days+1)
            if (d:=start+timedelta(days=i)).weekday()<5 and d.isoformat() not in CLOSED]

def next_day(last):
    dates=[ASOF,*schedule()]
    require(last in dates and last!=END,"CALENDAR_SCOPE_OR_EXHAUSTED")
    return dates[dates.index(last)+1]

def gate(last,day,now):
    require(day==next_day(last),"CALENDAR_NEXT_SESSION")
    require(isinstance(now,datetime) and now.utcoffset() is not None,"CLOCK_SCOPE")
    t=now.astimezone(r.h.w.TW)
    require(t.date()>date.fromisoformat(day) or
            (t.date()==date.fromisoformat(day) and t.time()>=time(20)),"CAPTURE_NOT_YET_ALLOWED")
    return t

def advance(state,source,models,day):
    cal,records,chip,queue=state
    require(day==next_day(cal[-1]),"CALENDAR_NEXT_SESSION")
    groups,nr,nc,nq,counts=x.advance_candidate(cal,records,chip,queue,source,day,cal+[day],minimum=1)
    scores=s.scores_for(groups,models,day,cal[-1])
    n=sum(g["joined_feature_rows"] for g in groups)
    require(n==24 and sum(len(z) for g in scores for z in g["scores"].values())==48,"SYNTHETIC_COUNTS")
    return (cal+[day],nr,nc,nq),groups,scores

def publish(folder,secret,state,groups,scores,parent,source_pin):
    cal,records,chip,queue=state;day=cal[-1]
    require(day==next_day(cal[-2]) and len(records)==len(chip)==len(queue)==24,"CHAIN_SCOPE")
    proof={"kind":KIND,"signal_date":day,"research_only":True,
        "parent_marker_sha256":parent,"synthetic_source_sha256":source_pin,
        "artifact_sha256":v.ARTIFACT_SHA,"calendar_sha256":daily.digest(cal),
        "technical_extension_rows":len(records),
        "technical_extension_sha256":daily.digest([[z["market"],z["stock_id"],day,z["technical"]] for z in records]),
        "chip_sha256":daily.digest(chip),"queue_sha256":daily.digest(queue),
        "groups_sha256":daily.digest(groups),"scores_sha256":daily.digest(scores)}
    folder.mkdir(exist_ok=False)
    tech=folder/"technical.v51seed";inst=folder/"institutional.v51seed"
    footer=seed.publish(tech,secret,cal,[daily.pack_state(z) for z in records],proof,expected_signal=day)
    payload={"kind":KIND,"proof":proof,"calendar":cal,"chip":chip,"queue":queue,
        "groups":groups,"scores":scores,"seed_records_sha256":footer["seed_records_sha256"]}
    sha=daily.seal(inst,secret,payload)
    marker={"kind":KIND,"date":day,"proof":proof,"technical_records":len(records),
        "technical_bytes":tech.stat().st_size,"technical_sha256":r.f.file_sha(tech),
        "institutional_bytes":inst.stat().st_size,"institutional_sha256":sha,
        "seed_records_sha256":footer["seed_records_sha256"],"synthetic_only":True,
        "trade_authorized":False,"model_release":"BLOCKED"}
    require(verify(folder,secret,marker,parent)==(state,groups,scores),"CHAIN_READBACK")
    o.write(folder/"report.json",marker)
    return r.f.file_sha(folder/"report.json")

def verify(folder,secret,marker,parent):
    tech=folder/"technical.v51seed";inst=folder/"institutional.v51seed"
    x.checked_file(tech,marker["technical_bytes"],marker["technical_sha256"])
    x.checked_file(inst,marker["institutional_bytes"],marker["institutional_sha256"])
    p=daily.open_state(daily.read_bounded(inst,daily.MAX_STATE+100),secret)
    proof=marker["proof"]
    require(p["kind"]==marker["kind"]==proof["kind"]==KIND
        and p["proof"]==proof and proof["parent_marker_sha256"]==parent
        and proof["artifact_sha256"]==v.ARTIFACT_SHA
        and marker["synthetic_only"] is True and marker["trade_authorized"] is False
        and marker["model_release"]=="BLOCKED"
        and p["seed_records_sha256"]==marker["seed_records_sha256"],"CHAIN_BINDING")
    cal,chip,queue,groups,scores=(p[k] for k in ("calendar","chip","queue","groups","scores"))
    require(cal[-1]==marker["date"]==proof["signal_date"]==next_day(cal[-2])
        and all(daily.digest(z)==proof[k] for k,z in (
            ("calendar_sha256",cal),("chip_sha256",chip),("queue_sha256",queue),
            ("groups_sha256",groups),("scores_sha256",scores))),"CHAIN_PROOF")
    records=[]
    footer=seed.readback(tech,secret,cal,proof,expected_signal=cal[-1],on_record=records.append)
    require(footer["seed_records_sha256"]==marker["seed_records_sha256"]
        and footer["records"]==marker["technical_records"]==len(records)==len(chip)==len(queue)==24
        and x.a.queue.normalized_next([daily.pack_state(z) for z in records],
            r.f.queue_sums(queue),cal[-1])==chip,"CHAIN_RESUME")
    x.checked_file(tech,marker["technical_bytes"],marker["technical_sha256"])
    x.checked_file(inst,marker["institutional_bytes"],marker["institutional_sha256"])
    return (cal,records,chip,queue),groups,scores

def reopen(folder,secret,pin,parent):
    marker=v.c.b.a.pinned(folder/"report.json",pin,1024*1024)
    result=verify(folder,secret,marker,parent)
    require(r.f.file_sha(folder/"report.json")==pin,"CHAIN_MARKER_DRIFT")
    return result

def synthetic_source(template,day,i):
    body=deepcopy(template)
    body["bodies"]["twse"]["date"]=day.replace("-","")
    body["bodies"]["tpex"]["date"]=day.replace("-","")
    body["bodies"]["tpex"]["tables"][0]["date"]="115/12/"+day[-2:]
    for market_rows in body["prices"].values():
        for (_,sid),bar in market_rows.items():
            bar["close"]=(1000+3*(int(sid)%100)+10*i)/100
            bar["volume"]=10000+int(sid)%100*100+i*100
    return body

def run(folder,models):
    from tests.test_v113f1_checkpoint_resume import fixture
    cal,records,chip,queue,template,_,_=fixture()
    state=(cal,records,chip,queue)
    secret=secrets.token_bytes(32);parent=None;summary=[];pins=[]
    for i,day in enumerate(schedule()[:3]):
        body=synthetic_source(template,day,i)
        # Canonicalize tuple-keyed bars before binding the source identity.
        source_pin=daily.digest({"prices":[[list(k),[[list(z),b] for z,b in sorted(rows.items())]]
                for k,rows in sorted(body["prices"].items())],
            "affected":[list(z) for z in sorted(body["affected"])],"bodies":body["bodies"]})
        new,groups,scores=advance(state,body,models,day)
        require(scores==s.scores_for(groups,models,day,state[0][-1]),"SCORE_REPLAY")
        dest=folder/day;pin=publish(dest,secret,new,groups,scores,parent,source_pin)
        state,g,sc=reopen(dest,secret,pin,parent)
        require((state,g,sc)==(new,groups,scores),"CHAIN_REOPEN_PARITY")
        pins.append((dest,pin,parent))
        summary.append({"date":day,"feature_rows":24,"score_rows":48,
            "parent_marker_sha256":parent,"marker_sha256":pin,"source_sha256":source_pin})
        parent=pin
    for dest,pin,prev in pins:reopen(dest,secret,pin,prev)
    return {"synthetic_sessions":summary,"feature_rows":72,"score_rows":144,
        "checkpoint_reopens":3,"all_checkpoints_reverified":True}

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--root",type=Path,required=True);p.add_argument("--output",type=Path,required=True)
    z=p.parse_args();root=z.root.absolute();out=z.output.absolute()
    for q in (root,*root.parents):o.safe_dir(q)
    require(out.parent==root and out.suffix==".json" and not out.exists() and not out.is_symlink(),"OUTPUT_SCOPE")
    prior=v.c.b.a.pinned(root/PARENT_NAME,PARENT_SHA,1024*1024)
    require(prior["status"]=="V113H3_ORCHESTRATOR_PREFLIGHT_COMPLETE"
        and prior["bundle_complete"] is False and prior["model_release"]=="BLOCKED","PARENT_SCOPE")
    _,models=v.load(root/o.NAMES["artifact"])
    with TemporaryDirectory(prefix="v113h4-",dir=root) as t:result=run(Path(t),models)
    report={**result,"status":"V113H4_CALENDAR_CHAIN_PREFLIGHT_COMPLETE",
        "parent_sha256":PARENT_SHA,"artifact_sha256":v.ARTIFACT_SHA,
        "scheduled_sessions":schedule(),"scheduled_closed_dates":list(CLOSED),
        "annual_schedule_sources":CALENDAR_SOURCES,"calendar_scope_end":END,
        "annual_schedule_manually_transcribed":True,"actual_session_calendar_verified":False,
        "synthetic_only":True,"temporary_checkpoints_removed":True,
        "actual_market_sessions_advanced":0,"real_vaults_opened":0,
        "live_scheduler_enabled":False,"prospective_protocol_activated":False,"profitability_verified":False,
        **{k:0 for k in r.d.ZERO},"trade_authorized":False,"model_release":"BLOCKED"}
    o.write(out,report)
    print(json.dumps({**report,"report_sha256":r.f.file_sha(out)},indent=2,allow_nan=False))
    print(out)

if __name__=="__main__":main()
