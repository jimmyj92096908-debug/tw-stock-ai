"""V113F: encrypted Dec 4 continuation checkpoint from the accepted replay.

Reuses existing authenticated seed and chip serializers. Only a final marker
makes a pair eligible for future resume. No future prices or new predictions.
"""
import argparse
import hashlib
import json
import math
from pathlib import Path
import re
from scripts import v113d6_post_cutoff_research_inference as d

p=d.parent;a=d.a;v=d.v;seed=a.seed;daily=a.daily;require=a.require
DAY=d.DATES[-1]
FEATURE_SHA=d.FEATURE_SHA

def queue_sums(state):
    require(isinstance(state,list) and 0<len(state)<=4000,"QUEUE_SIZE")
    keys=[];sums={}
    for row in state:
        require(isinstance(row,list) and len(row)==3,"QUEUE_ROW")
        m,s,q=row
        require(m in a.MARKETS and isinstance(s,str) and re.fullmatch("[0-9]{4}",s)
            and s not in ("1589","1808") and isinstance(q,list) and 1<=len(q)<=20,"QUEUE_KEY")
        keys.append((m,s))
        require(all(isinstance(z,list) and len(z)==3 and all(type(x) is int
            and abs(x)<=10**13 for x in z) for z in q),"QUEUE_VALUES")
        if len(q)==20:sums[m,s]=tuple(sum(z[j] for z in q) for j in range(3))
    require(keys==sorted(set(keys)),"QUEUE_ORDER")
    return sums

def validate_final(records,chip,state,calendar,saved):
    require(len(calendar)==1221 and calendar[-5:]==list(d.DATES)
        and calendar==sorted(set(calendar)),"CHECKPOINT_CALENDAR")
    keys=[(r["market"],r["stock_id"]) for r in records]
    require(keys==sorted(set(keys)) and len(records)==sum(d.TECH[-2:])
        and len(chip)==saved["sessions"][-1]["next_normalized_chip_rows"],"CHECKPOINT_COUNTS")
    for r in records:seed.unpack(r,calendar,expected_signal=DAY)
    packed=[daily.pack_state(r) for r in records]
    sums=queue_sums(state)
    require(a.queue.normalized_next(packed,sums,DAY)==chip,"CHECKPOINT_CHIP_PARITY")
    tech=[[r["market"],r["stock_id"],DAY,r["technical"]] for r in records]
    proof={"signal_date":DAY,"feature_report_sha256":FEATURE_SHA,
        "week_source_sha256":a.WEEK_SHA,"calendar_sha256":daily.digest(calendar),
        "technical_extension_rows":len(records),"technical_extension_sha256":daily.digest(tech),
        "normalized_chip_sha256":daily.digest(chip),"rolling_state_sha256":daily.digest(state),
        "research_only":True}
    return packed,proof

def replay(root,supplement,folder,capture,diag,secret,saved):
    expected=d.validate_report(saved)
    diagnostic=v.c.b.a.pinned(diag,p.DIAG_SHA,1024*1024)
    p.validate_diagnostic(diagnostic)
    sources=a.load_week(folder)
    old_prices=p.original_prices(root,folder,sources)
    cal=list(daily.load_frozen_calendar(root,supplement))
    require(len(cal)==1216 and cal[-1]==d.CUTOFF,"CALENDAR")
    chip_report=a.discover_chip_report(root)
    sums=a.prior_sums(root,cal,capture)
    cal.append(d.DATES[0])
    records,chip,state=daily.verify_states(root,secret,cal,a.seed_proof(),chip_report,with_queue=True)
    initial=p.select_initial(records,old_prices,sources[d.DATES[0]],diagnostic)
    technical,prior_chip,joined=a.seed_join(records,sums,initial,cal)
    groups=a.groups(d.DATES[0],cal[-2],technical,prior_chip,joined)
    require(groups==expected[:2] and len(chip)==saved["sessions"][0]["next_normalized_chip_rows"],"INITIAL_REPLAY")
    for i,day in enumerate(d.DATES[1:],1):
        g,records,chip,state,counts=a.advance_one(records,chip,state,sources[day],cal,day)
        cal.append(day)
        prior=saved["sessions"][i]
        require(g==expected[2*i:2*i+2] and len(records)==prior["technical_state_rows"]
            and len(chip)==prior["next_normalized_chip_rows"]
            and counts==prior["extension_counts"],"DAILY_REPLAY_DRIFT")
        print("V113F",day,"EXACT_REPLAY",len(records),len(chip),flush=True)
    return cal,records,chip,state

def publish_checkpoint(dest,secret,calendar,records,chip,state,saved):
    packed,proof=validate_final(records,chip,state,calendar,saved)
    dest.mkdir(exist_ok=False)
    tech_path=dest/"technical.v51seed"
    chip_path=dest/"institutional.v51seed"
    footer=seed.publish(tech_path,secret,calendar,packed,proof,expected_signal=DAY)
    payload={"kind":"V113F_DEC04_CONTINUATION","calendar":calendar,"proof":proof,
        "seed_records_sha256":footer["seed_records_sha256"],"normalized_chip":chip,"queue":state}
    chip_sha=daily.seal(chip_path,secret,payload)
    require(daily.open_state(daily.read_bounded(chip_path,daily.MAX_STATE+100),secret)==payload,"CHIP_READBACK")
    require(len(chip)>0 and footer["records"]==len(records),"CHECKPOINT_READBACK")
    # No marker is published until both encrypted outputs authenticate.
    report={"status":"V113F_DEC04_ENCRYPTED_CHECKPOINT_COMPLETE",
        "signal_date":DAY,"feature_report_sha256":FEATURE_SHA,"week_source_sha256":a.WEEK_SHA,
        "exact_feature_groups_replayed":10,"feature_rows_replayed":7123,
        "calendar_sessions":len(calendar),"technical_records":len(records),
        "technical_by_market":footer["issuer_counts"],"normalized_chip_rows":len(chip),
        "queue_rows":len(state),"proof":proof,"seed_records_sha256":footer["seed_records_sha256"],
        "technical_file":tech_path.name,"technical_bytes":tech_path.stat().st_size,
        "technical_ciphertext_sha256":file_sha(tech_path),
        "institutional_file":chip_path.name,"institutional_bytes":chip_path.stat().st_size,
        "institutional_ciphertext_sha256":chip_sha,"both_authenticated_readback":True,
        "queue_normalization_exact":True,"full_snapshot_reopened":False,"real_vaults_opened":1,
        "continuation_roster_only":True,"independent_calendar_verified":False,
        "historical_availability_verified":False,"eligible_roster_verified":False,
        "corporate_action_coverage_verified":False,"live_scheduler_enabled":False,
        "prospective_protocol_activated":False,"profitability_verified":False,
        **{k:0 for k in d.ZERO},"trade_authorized":False,"model_release":"BLOCKED"}
    raw=a.e.t.json_bytes(report)
    a.e.t.write_once(dest/"report.json",raw)
    return report,hashlib.sha256(raw).hexdigest()

def file_sha(path):
    h=hashlib.sha256()
    with path.open("rb") as f:
        for b in iter(lambda:f.read(1024*1024),b""):h.update(b)
    return h.hexdigest()

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    for n in ("root","calendar-supplement","sources","capture","diagnostic","features","vault","output"):
        parser.add_argument("--"+n,type=Path,required=True)
    x=parser.parse_args();root=x.root.absolute();dest=x.output.absolute()
    dirs=[x.calendar_supplement.absolute(),x.sources.absolute(),x.capture.absolute()]
    diag=x.diagnostic.absolute();features=x.features.absolute()
    require(all(q.parent==root for q in dirs+[diag,features,dest])
        and not any(v.p._is_reparse(q) or not q.is_dir() or (q/".git").exists() for q in (root,*root.parents,*dirs))
        and not any(v.p._is_reparse(q) for q in (diag,features))
        and not dest.exists() and not dest.is_symlink(),"PRIVATE_SCOPE")
    saved=v.c.b.a.pinned(features,FEATURE_SHA,16*1024*1024)
    d.validate_report(saved)
    from scripts.twse_archive_key_vault import load_archive_key_hex
    key=load_archive_key_hex(x.vault)
    try:secret=seed.secret_from_key(key)
    finally:del key
    try:
        cal,records,chip,state=replay(root,*dirs,diag,secret,saved)
        report,sha=publish_checkpoint(dest,secret,cal,records,chip,state,saved)
    finally:del secret
    print(json.dumps({**report,"report_sha256":sha},indent=2,allow_nan=False))
    print(dest)

if __name__=="__main__":main()
