"""V113E.3: private pre-entry commitment candidate for December 4 scores.

This is NOT a prospective signal generated on December 4. It commits the
already reconstructed historical signals before a conservative local deadline.
Only the byte digest is printed for a possible independent timestamp receipt.
No publication, external requests, future prices, or protocol activation.
"""
import argparse
from datetime import datetime,timezone,timedelta
import hashlib
import json
import math
from pathlib import Path
import secrets
from scripts import v113e2_fixed_horizon_settlement_core as c

p=c.p;e=c.e;d=c.d;v=c.v;a=c.a;require=c.require
CORE_SHA="d7a9236a46eaf867d3bec0bd7bf88554b8854f49918f4091512eaab5886afa61"
TZ=timezone(timedelta(hours=8))
START=datetime(2026,12,5,tzinfo=TZ)
DEADLINE=datetime(2026,12,7,tzinfo=TZ)
KEYS=(("twse",5,894,179),("twse",20,894,179),("tpex",5,520,104),("tpex",20,520,104))

def declared_time(now):
    require(isinstance(now,datetime) and now.tzinfo is not None
        and now.utcoffset() is not None,"LOCAL_TIMEZONE")
    t=now.astimezone(TZ)
    require(START<=t<DEADLINE,"LOCAL_COMMITMENT_WINDOW_CLOSED")
    return t.isoformat(timespec="microseconds")

def latest_windows(reg):
    require(reg["status"]=="V113E_HISTORICAL_SETTLEMENT_REGISTRY_READY"
        and reg["observation_cutoff"]==e.ASOF
        and reg["windows_sha256"]==v.a.digest(reg["windows"])
        and len(reg["windows"])==20 and reg["selected_research_paths"]==2856,
        "REGISTRY_SCOPE")
    rows=[w for w in reg["windows"] if w["signal_date"]==e.ASOF]
    require([(w["market"],w["horizon"],w["cohort_rows"],w["selection_count"])
        for w in rows]==list(KEYS),"LATEST_WINDOW_ROSTER")
    for w in rows:
        chosen=w["selected"]
        require(w["entry_date_candidate"] is None and w["endpoint_date_candidate"] is None
            and w["entry_session_offset"]==1 and w["endpoint_session_offset"]==w["horizon"]
            and w["settled"] is False and w["net_return"] is None
            and w["primary_stride_arm"] is False
            and w["missing_outcome_policy"]=="WINDOW_NET_UNKNOWN_NO_IMPUTATION"
            and len(chosen)==w["selection_count"] and v.a.digest(chosen)==w["selected_sha256"],
            "LATEST_PENDING_SCOPE")
        require(all(set(r)=={"stock_id","rank","score"} and type(r["rank"]) is int
            and r["rank"]==i+1 and type(r["stock_id"]) is str
            and len(r["stock_id"])==4 and r["stock_id"].isascii() and r["stock_id"].isdigit()
            and r["stock_id"] not in ("1589","1808") and type(r["score"]) in (int,float)
            and math.isfinite(r["score"]) for i,r in enumerate(chosen))
            and len({r["stock_id"] for r in chosen})==len(chosen)
            and chosen==sorted(chosen,key=lambda r:(-r["score"],r["stock_id"])),"LATEST_SELECTION_SCHEMA")
    return rows

def build(reg,core,now,nonce):
    t=declared_time(now)
    require(type(nonce) is str and len(nonce)==64 and all(x in "0123456789abcdef" for x in nonce),
        "NONCE_SCHEMA")
    require(core["status"]=="V113E2_FIXED_HORIZON_CORE_PENDING_AUDIT_COMPLETE"
        and core["exact_evidence_replay"] is True and core["observation_cutoff"]==e.ASOF
        and core["windows_sha256"]==v.a.digest(core["windows"])
        and core["counts"]=={"PENDING_ENDPOINT":2283,"ENTRY_SESSION_NOT_OBSERVED":566,
            "OBSERVED_ACTION_REVIEW":5,"OBSERVED_QUOTE_GAP_REVIEW":2}
        and core["settled_paths"]==core["scenario_complete_paths"]==0
        and core["profitability_verified"] is False and core["model_release"]=="BLOCKED",
        "CORE_SCOPE")
    rows=latest_windows(reg)
    matching=[w for w in core["windows"] if w["signal_date"]==e.ASOF]
    require(len(matching)==4,"CORE_LATEST_ROSTER")
    for w,z in zip(rows,matching,strict=True):
        require((w["market"],w["horizon"],w["selected_sha256"],w["selection_count"])==
            (z["market"],z["horizon"],z["selected_sha256"],z["path_count"])
            and z["counts"]=={"ENTRY_SESSION_NOT_OBSERVED":w["selection_count"]}
            and z["observed_holding_sessions"]==0
            and z["entry_date_candidate"] is None and z["endpoint_date_candidate"] is None
            and z["settled"] is False and z["net_return"] is None
            and z["rows_sha256"]==v.a.digest(z["rows"]),"CORE_LATEST_SCOPE")
        require(len(z["rows"])==len(w["selected"]) and all(
            r["stock_id"]==s["stock_id"] and r["rank"]==s["rank"]
            and r["entry_open_units"] is None and r["endpoint_close_units"] is None
            and r["scenario_net_returns"] is None and r["actual_fill_verified"] is False
            and r["status"]=="ENTRY_SESSION_NOT_OBSERVED"
            for r,s in zip(z["rows"],w["selected"],strict=True)),"CORE_LATEST_PATH")
    require(sum(w["selection_count"] for w in rows)==566,"COMMITMENT_COUNT")
    return {"status":"V113E3_LOCAL_PREENTRY_COMMITMENT_CANDIDATE",
        "local_created_at_declared":t,"local_deadline_declared":DEADLINE.isoformat(),
        "local_clock_independently_verified":False,"nonce":nonce,
        "frozen_artifact_sha256":v.ARTIFACT_SHA,"feature_report_sha256":d.FEATURE_SHA,
        "inference_report_sha256":e.INFERENCE_SHA,"registry_sha256":p.REGISTRY_SHA,
        "settlement_core_sha256":CORE_SHA,"registered_protocol_sha256":v.b.PROTOCOL_SHA,
        "signal_date":e.ASOF,"signal_generation_kind":"HISTORICAL_RECONSTRUCTION",
        "selected_windows":rows,"selected_windows_sha256":v.a.digest(rows),
        "window_count":4,"selected_paths":566,"primary_stride_windows":0,
        "historical_primary_arm_unchanged":True,"no_retroactive_signal_claim":True,
        "executable_dependency_manifest_sha256":None,"eligible_roster_sha256":None,
        "registered_calendar_sha256":None,"source_availability_evidence_sha256":None,
        "independent_timestamp_receipt":None,"independent_timestamp_verified":False,
        "official_calendar_verified":False,"historical_availability_verified":False,
        "eligible_roster_verified":False,"full_executable_dependency_manifest_verified":False,
        "preentry_commitment_independently_verified":False,
        "prospective_protocol_activated":False,"historical_replay_only":True,
        "profitability_verified":False,"settled_paths":0,"actual_fills":0,
        "external_publications":0,"historical_archives_opened":0,"real_vaults_opened":0,
        **{k:0 for k in d.ZERO},"trade_authorized":False,"model_release":"BLOCKED"}

def run(core_path,evidence,registry,inference,features,artifact,folder):
    core=v.c.b.a.pinned(core_path,CORE_SHA,8*1024*1024)
    replay=c.run(evidence,registry,inference,features,artifact,folder)
    require(v.a.digest(core)==v.a.digest(replay),"CORE_EXACT_REPLAY")
    reg=v.c.b.a.pinned(registry,p.REGISTRY_SHA,4*1024*1024)
    return build(reg,core,datetime.now(timezone.utc),secrets.token_hex(32))

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    for name in ("root","core","evidence","registry","inference","features","artifact","sources","output"):
        parser.add_argument("--"+name,type=Path,required=True)
    x=parser.parse_args();root=x.root.absolute();out=x.output.absolute()
    inputs=[q.absolute() for q in (x.core,x.evidence,x.registry,x.inference,x.features,x.artifact)]
    folder=x.sources.absolute()
    require(all(q.parent==root for q in inputs+[out,folder])
        and not any(v.p._is_reparse(q) or not q.is_dir() or (q/".git").exists()
            for q in (root,*root.parents,folder))
        and not any(v.p._is_reparse(q) for q in inputs)
        and out.suffix==".json" and not out.exists() and not out.is_symlink(),"PRIVATE_SCOPE")
    declared_time(datetime.now(timezone.utc))
    r=run(*inputs,folder)
    raw=a.e.t.json_bytes(r);require(len(raw)<=4*1024*1024,"OUTPUT_SIZE")
    a.e.t.write_once(out,raw)
    # Do not print nonce, scores, or selected IDs. Only byte digest may be
    # independently timestamped later. Local creation time is untrusted.
    print(json.dumps({**{k:z for k,z in r.items() if k not in ("nonce","selected_windows")},
        "commitment_file_sha256":hashlib.sha256(raw).hexdigest()},indent=2,allow_nan=False))
    print(out)

if __name__=="__main__":main()
