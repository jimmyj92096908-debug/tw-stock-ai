"""V113F.2 synthetic two-session cycle; never a live signal or real checkpoint.

Use the accepted one-session transition and existing encrypted serializers.
The real frozen model is loaded read-only by the CLI. All source rows and
encryption keys used for this preflight are synthetic and temporary.
"""
import argparse
from copy import deepcopy
import json
from pathlib import Path
import secrets
import tempfile
from scripts import v113f1_checkpoint_resume as x

f=x.f;d=x.d;daily=x.daily;seed=x.seed;require=x.require
KIND="V113F2_SYNTHETIC_ONLY"
DAYS=("2026-12-07","2026-12-08")

def synthetic_close(sid,i):
    # Integer cents first; conversion once gives a canonical decimal string
    # for the existing Decimal(str(price)) four-place validation.
    require(type(i) is int and i in (0,1),"SYNTHETIC_DAY_INDEX")
    require(isinstance(sid,str) and len(sid)==4 and sid.isascii()
        and sid.isdigit() and 0<=int(sid)%100<=11,"SYNTHETIC_ID_SCOPE")
    return (1000+3*(int(sid)%100)+10*i)/100

def scores_for(groups,models,day,lag):
    require([g["market"] for g in groups]==list(x.a.MARKETS),"SYNTHETIC_MARKETS")
    out=[]
    for g in groups:
        rows=g["rows"]
        require(g["date"]==day and g["chip_source_date"]==lag
            and g["joined_feature_rows"]==len(rows)
            and d.v.a.digest(rows)==g["feature_sha256"]
            and all(set(r)=={"stock_id","features"} and len(r["features"])==15
                and all(type(z) in (int,float) for z in r["features"]) for r in rows),
            "SYNTHETIC_GROUP_SCOPE")
        score=d.score_matrix([r["stock_id"] for r in rows],[r["features"] for r in rows],models)
        out.append({"market":g["market"],"date":day,"synthetic_only":True,**score})
    return out

def verify_pair(folder,secret,marker):
    tech=folder/"technical.v51seed";inst=folder/"institutional.v51seed"
    x.checked_file(tech,marker["technical_bytes"],marker["technical_sha256"])
    x.checked_file(inst,marker["institutional_bytes"],marker["institutional_sha256"])
    p=daily.open_state(daily.read_bounded(inst,daily.MAX_STATE+100),secret)
    require(p["kind"]==KIND and p["proof"]==marker["proof"] and
        p["seed_records_sha256"]==marker["seed_records_sha256"],"SYNTHETIC_BINDING")
    cal=p["calendar"];chip=p["chip"];queue=p["queue"];proof=p["proof"]
    require(cal[-1]==marker["date"]==proof["signal_date"]
        and daily.digest(cal)==proof["calendar_sha256"]
        and daily.digest(chip)==proof["chip_sha256"]
        and daily.digest(queue)==proof["queue_sha256"],"SYNTHETIC_STATE_DRIFT")
    records=[]
    footer=seed.readback(tech,secret,cal,proof,expected_signal=cal[-1],on_record=records.append)
    require(footer["seed_records_sha256"]==marker["seed_records_sha256"]
        and footer["records"]==marker["records"]==len(records)
        and x.a.queue.normalized_next([daily.pack_state(r) for r in records],
            f.queue_sums(queue),cal[-1])==chip,"SYNTHETIC_RESUME_PARITY")
    x.checked_file(tech,marker["technical_bytes"],marker["technical_sha256"])
    x.checked_file(inst,marker["institutional_bytes"],marker["institutional_sha256"])
    return cal,records,chip,queue

def publish(folder,secret,cal,records,chip,queue,groups,scores,parent):
    day=cal[-1]
    require(day in DAYS and len(records)==24 and len(chip)==24 and len(queue)==24,"SYNTHETIC_SCOPE")
    packed=[daily.pack_state(r) for r in records]
    technical=[[r["market"],r["stock_id"],day,r["technical"]] for r in records]
    proof={"signal_date":day,"kind":KIND,"research_only":True,
        "parent_marker_sha256":parent,"calendar_sha256":daily.digest(cal),
        "technical_extension_rows":len(records),"technical_extension_sha256":daily.digest(technical),
        "chip_sha256":daily.digest(chip),"queue_sha256":daily.digest(queue),
        "groups_sha256":daily.digest(groups),"scores_sha256":daily.digest(scores)}
    folder.mkdir(exist_ok=False)
    tech=folder/"technical.v51seed";inst=folder/"institutional.v51seed"
    footer=seed.publish(tech,secret,cal,packed,proof,expected_signal=day)
    sha=daily.seal(inst,secret,{"kind":KIND,"proof":proof,"calendar":cal,
        "chip":chip,"queue":queue,"seed_records_sha256":footer["seed_records_sha256"]})
    marker={"kind":KIND,"date":day,"proof":proof,"records":len(records),
        "technical_bytes":tech.stat().st_size,"technical_sha256":f.file_sha(tech),
        "institutional_bytes":inst.stat().st_size,"institutional_sha256":sha,
        "seed_records_sha256":footer["seed_records_sha256"],"synthetic_only":True,
        "trade_authorized":False,"model_release":"BLOCKED"}
    require(verify_pair(folder,secret,marker)==(cal,records,chip,queue),"SYNTHETIC_READBACK")
    x.a.e.t.write_once(folder/"report.json",x.a.e.t.json_bytes(marker))
    return f.file_sha(folder/"report.json")

def reopen(folder,secret,pin):
    marker=d.v.c.b.a.pinned(folder/"report.json",pin,1024*1024)
    require(marker["kind"]==KIND and marker["synthetic_only"] is True
        and marker["trade_authorized"] is False and marker["model_release"]=="BLOCKED",
        "SYNTHETIC_MARKER_SCOPE")
    state=verify_pair(folder,secret,marker)
    require(f.file_sha(folder/"report.json")==pin,"SYNTHETIC_MARKER_CHANGED")
    return state

def run(folder,models):
    # Deliberately reuse the accepted synthetic fixture; no real data loader.
    from tests.test_v113f1_checkpoint_resume import fixture
    cal,records,chip,queue,source,_,_=fixture()
    secret=secrets.token_bytes(32)
    parent=None;summary=[];pins=[]
    for i,day in enumerate(DAYS):
        body=deepcopy(source)
        body["bodies"]["twse"]["date"]=day.replace("-","")
        body["bodies"]["tpex"]["date"]=day.replace("-","")
        body["bodies"]["tpex"]["tables"][0]["date"]="115/12/"+day[-2:]
        # Introduce cross-sectional and time variation using only synthetic bars.
        for market_rows in body["prices"].values():
            for (_,sid),bar in market_rows.items():
                bar["close"]=synthetic_close(sid,i)
                bar["volume"]=10000+int(sid)%100*100+i*100
        groups,nr,nc,nq,counts=x.advance_candidate(cal,records,chip,queue,body,day,cal+[day],minimum=1)
        scores=scores_for(groups,models,day,cal[-1])
        require(scores==scores_for(groups,models,day,cal[-1]),"SYNTHETIC_SCORE_DRIFT")
        require(sum(g["joined_feature_rows"] for g in groups)==24
            and sum(len(s) for g in scores for s in g["scores"].values())==48,"SYNTHETIC_COUNTS")
        dest=folder/day
        pin=publish(dest,secret,cal+[day],nr,nc,nq,groups,scores,parent)
        cal,records,chip,queue=reopen(dest,secret,pin)
        require((records,chip,queue)==(nr,nc,nq),"SYNTHETIC_RESTART")
        pins.append((dest,pin))
        summary.append({"synthetic_date":day,"feature_rows":24,"score_rows":48,
            "selected_research_paths":sum(r["research_top20"] for g in scores for s in g["scores"].values() for r in s),
            "group_sha256":daily.digest(groups),"score_sha256":daily.digest(scores),
            "checkpoint_reopened":True,"parent_marker_sha256":parent,"marker_sha256":pin})
        parent=pin
    for dest,pin in pins:reopen(dest,secret,pin)
    return {"sessions":summary,"feature_rows":48,"score_rows":96,
        "checkpoint_reopens":2,"both_parent_checkpoints_reverified":True}

def main():
    p=argparse.ArgumentParser(description=__doc__)
    for n in ("root","artifact","output"):p.add_argument("--"+n,type=Path,required=True)
    z=p.parse_args();root=z.root.absolute();artifact=z.artifact.absolute();out=z.output.absolute()
    require(artifact.parent==out.parent==root and out.suffix==".json"
        and not out.exists() and not out.is_symlink()
        and not any(f.v.p._is_reparse(q) or not q.is_dir() or (q/".git").exists()
                    for q in (root,*root.parents)),"PRIVATE_SCOPE")
    _,models=d.v.load(artifact)
    with tempfile.TemporaryDirectory(prefix="v113f2-",dir=root) as t:
        result=run(Path(t),models)
    report={"status":"V113F2_SYNTHETIC_DAILY_CYCLE_PREFLIGHT_COMPLETE",
        **result,"frozen_artifact_sha256":d.v.ARTIFACT_SHA,
        "synthetic_only":True,"synthetic_key_only":True,"temporary_checkpoints_removed":True,
        "actual_market_sessions_advanced":0,"real_vaults_opened":0,"full_snapshot_reopened":False,
        "live_scheduler_enabled":False,"prospective_protocol_activated":False,
        "profitability_verified":False,**{k:0 for k in d.ZERO},
        "trade_authorized":False,"model_release":"BLOCKED"}
    x.a.e.t.write_once(out,x.a.e.t.json_bytes(report))
    print(json.dumps({**report,"report_sha256":f.file_sha(out)},indent=2,allow_nan=False))
    print(out)

if __name__=="__main__":main()
