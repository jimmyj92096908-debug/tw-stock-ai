"""V113F.1: independently reopen accepted Dec 4 checkpoint.

The CLI only authenticates the existing checkpoint. A pure single-session
transition is exercised with synthetic inputs by tests. No future market data
is acquired and no real new signal is produced.
"""
import argparse
from datetime import date
import json
from pathlib import Path
from scripts import v113f_dec04_encrypted_checkpoint as f

a=f.a;d=f.d;daily=f.daily;seed=f.seed;require=f.require
MARKER_SHA="7f0fb7b66709afa457cd60d5dac8628a88c86514a37bc19b2e5ef8fc3c1daa8b"
TECH_SHA="8304bdd9bc18b3c692c5e55924d89d2681d16d0d6f99fd2283b6628356cac995"
CHIP_SHA="3cb3bb5a229f833652a52d92abb15f9137c0dd7a6723e4dbd23d11c3f5854596"
RECORD_SHA="1840a628686c0e5d2793be92a7c7bff59a759aeeee300026e8d3d641f2e5ed7c"
PROOF={"signal_date":f.DAY,"feature_report_sha256":f.FEATURE_SHA,
    "week_source_sha256":a.WEEK_SHA,
    "calendar_sha256":"e8bcf2c9b77a76a0417ae9d0dc131945b9a18064529c0b36b42d283165b2a383",
    "technical_extension_rows":1476,
    "technical_extension_sha256":"47dafca359daebe506fb1cf323cb218fdf1e8828da82ad13858bfa52b84d3403",
    "normalized_chip_sha256":"0f7e767f3a4c67ec64469973ea29e6f47cb3e8c0081dac10544954d8b920982a",
    "rolling_state_sha256":"8391992667227e05f91fceb51a723101f067b074222cdb3b8f57427f06a64604",
    "research_only":True}

def validate_marker(r):
    expected={"status":"V113F_DEC04_ENCRYPTED_CHECKPOINT_COMPLETE","signal_date":f.DAY,
        "feature_report_sha256":f.FEATURE_SHA,"week_source_sha256":a.WEEK_SHA,
        "exact_feature_groups_replayed":10,"feature_rows_replayed":7123,"calendar_sessions":1221,
        "technical_records":1476,"technical_by_market":{"twse":899,"tpex":577},
        "normalized_chip_rows":1409,"queue_rows":1842,"proof":PROOF,"seed_records_sha256":RECORD_SHA,
        "technical_file":"technical.v51seed","technical_bytes":29599375,"technical_ciphertext_sha256":TECH_SHA,
        "institutional_file":"institutional.v51seed","institutional_bytes":709807,"institutional_ciphertext_sha256":CHIP_SHA,
        "real_vaults_opened":1,"model_release":"BLOCKED"}
    require(all(r.get(k)==z for k,z in expected.items())
        and all(r.get(k) is True for k in ("both_authenticated_readback","queue_normalization_exact","continuation_roster_only"))
        and all(r.get(k) is False for k in ("full_snapshot_reopened","independent_calendar_verified",
            "historical_availability_verified","eligible_roster_verified","corporate_action_coverage_verified",
            "live_scheduler_enabled","prospective_protocol_activated","profitability_verified","trade_authorized"))
        and all(type(r.get(k)) is int and r[k]==0 for k in d.ZERO),"CHECKPOINT_MARKER_SCOPE")
    return r

def checked_file(path,size,pin):
    require(not f.v.p._is_reparse(path) and path.is_file() and path.stat().st_size==size
        and f.file_sha(path)==pin,"CHECKPOINT_CIPHERTEXT_PIN")

def load_checkpoint(folder,secret):
    r=validate_marker(f.v.c.b.a.pinned(folder/"report.json",MARKER_SHA,1024*1024))
    tech=folder/r["technical_file"];inst=folder/r["institutional_file"]
    checked_file(tech,r["technical_bytes"],TECH_SHA)
    checked_file(inst,r["institutional_bytes"],CHIP_SHA)
    obj=daily.open_state(daily.read_bounded(inst,daily.MAX_STATE+100),secret)
    require(set(obj)=={"kind","calendar","proof","seed_records_sha256","normalized_chip","queue"}
        and obj["kind"]=="V113F_DEC04_CONTINUATION" and obj["proof"]==PROOF
        and obj["seed_records_sha256"]==RECORD_SHA,"CHIP_STATE_BINDING")
    cal=obj["calendar"];chip=obj["normalized_chip"];queue=obj["queue"]
    require(len(cal)==1221 and daily.digest(cal)==PROOF["calendar_sha256"]
        and len(chip)==1409 and len(queue)==1842,"CHIP_STATE_COUNTS")
    records=[]
    footer=seed.readback(tech,secret,cal,PROOF,expected_signal=f.DAY,on_record=records.append)
    require(footer["records"]==1476 and footer["issuer_counts"]==r["technical_by_market"]
        and footer["seed_records_sha256"]==RECORD_SHA,"TECH_STATE_BINDING")
    packed,proof=f.validate_final(records,chip,queue,cal,{"sessions":[{"next_normalized_chip_rows":1409}]})
    require(proof==PROOF and len(packed)==1476,"RESUME_PROOF_DRIFT")
    checked_file(tech,r["technical_bytes"],TECH_SHA)
    checked_file(inst,r["institutional_bytes"],CHIP_SHA)
    require(f.file_sha(folder/"report.json")==MARKER_SHA,"MARKER_CHANGED")
    return cal,records,chip,queue

def advance_candidate(calendar,records,chip,state,source,day,declared_sessions,*,minimum=500):
    """Pure transition; declared sessions and parsed sources are NOT official proof."""
    require(isinstance(calendar,list) and len(calendar)>=240 and calendar==sorted(set(calendar))
        and declared_sessions==calendar+[day] and day>calendar[-1]
        and all(date.fromisoformat(x).isoformat()==x for x in declared_sessions),"NEXT_SESSION_SCOPE")
    require(set(source)=={"prices","affected","bodies"},"NEXT_SOURCE_SCOPE")
    require(a.queue.normalized_next([daily.pack_state(r) for r in records],
        f.queue_sums(state),calendar[-1])==chip,"PARENT_CHIP_PARITY")
    packed=[]
    technical,counts=daily.build_rows(records,source["prices"],source["affected"],calendar,
        packed=packed,signal=day,lag=calendar[-1])
    require(len(technical)==len(packed) and sum(sum(c.values()) for c in counts.values())==len(records),"NEXT_TECH_CONSERVATION")
    joined=daily.join_features(technical,chip,signal=day)
    require(daily.coverage_gate(joined,chip),"NEXT_COVERAGE_REVIEW")
    next_state,sums,_=a.queue.advance_queue(calendar[-20:],day,state,source["bodies"],minimum=minimum)
    next_chip=a.queue.normalized_next(packed,sums,day)
    next_records=[seed.unzip_record(p) for p in packed]
    groups=a.groups(day,calendar[-1],technical,chip,joined)
    require(len(next_records)<=len(records) and
        {(r["market"],r["stock_id"]) for r in next_records}<={(r["market"],r["stock_id"]) for r in records},
        "NEXT_ROSTER")
    return groups,next_records,next_chip,next_state,{m:dict(c) for m,c in counts.items()}

def main():
    p=argparse.ArgumentParser(description=__doc__)
    for n in ("root","checkpoint","vault","output"):p.add_argument("--"+n,type=Path,required=True)
    x=p.parse_args();root=x.root.absolute();folder=x.checkpoint.absolute();out=x.output.absolute()
    require(folder.parent==out.parent==root and folder.is_dir()
        and not any(f.v.p._is_reparse(q) or not q.is_dir() or (q/".git").exists() for q in (root,*root.parents,folder))
        and out.suffix==".json" and not out.exists() and not out.is_symlink(),"PRIVATE_SCOPE")
    validate_marker(f.v.c.b.a.pinned(folder/"report.json",MARKER_SHA,1024*1024))
    from scripts.twse_archive_key_vault import load_archive_key_hex
    key=load_archive_key_hex(x.vault)
    try:secret=seed.secret_from_key(key)
    finally:del key
    try:cal,records,chip,queue=load_checkpoint(folder,secret)
    finally:del secret
    report={"status":"V113F1_CHECKPOINT_RESUME_PREFLIGHT_COMPLETE","signal_date":f.DAY,
        "parent_marker_sha256":MARKER_SHA,"technical_ciphertext_sha256":TECH_SHA,
        "institutional_ciphertext_sha256":CHIP_SHA,"seed_records_sha256":RECORD_SHA,
        "calendar_sessions":len(cal),"technical_records":len(records),"normalized_chip_rows":len(chip),
        "queue_rows":len(queue),"both_authenticated_readback":True,"checkpoint_proof_exact_match":True,
        "queue_normalization_exact":True,"original_checkpoint_unchanged":True,
        "full_snapshot_reopened":False,"prior_week_replayed":False,"real_vaults_opened":1,
        "real_next_session_advanced":False,"independent_calendar_verified":False,
        "eligible_roster_verified":False,"corporate_action_coverage_verified":False,
        "live_scheduler_enabled":False,"prospective_protocol_activated":False,
        "profitability_verified":False,**{k:0 for k in d.ZERO},"trade_authorized":False,"model_release":"BLOCKED"}
    a.e.t.write_once(out,a.e.t.json_bytes(report))
    print(json.dumps({**report,"report_sha256":f.file_sha(out)},indent=2,allow_nan=False))
    print(out)

if __name__=="__main__":main()
