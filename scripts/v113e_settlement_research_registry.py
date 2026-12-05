"""V113E: immutable historical research settlement registry, no trade orders.

Bind every selected path to the exact V113D6 replay and its frozen protocol.
Daily windows are overlapping diagnostics. The primary non-overlapping arm
starts at the first signal for each horizon/market. No future calendar is
invented, no entry or exit is asserted, and no outcome is read.
"""
import argparse
import hashlib
import json
import math
from pathlib import Path
from scripts import v113d6_post_cutoff_research_inference as d

v=d.v;require=d.require
INFERENCE_SHA="28edbd4762a2089ca55e4a8ab980a9146c31534b80bb2b1b5d6af2bff0f3252e"
ASOF=d.DATES[-1]
PROTOCOL=v.a.protocol()

def plan_window(cohort,h,observed_sessions):
    days=tuple(observed_sessions)
    require(days==tuple(d.DATES) and cohort["date"] in days
        and cohort["market"] in d.a.MARKETS and type(h) is int and h in (5,20),"PLAN_SCOPE")
    i=days.index(cohort["date"]);n=cohort["cohort_rows"]
    rows=cohort["scores"][str(h)]
    require(type(n) is int and n>=10 and len(rows)==n,"SCORE_COUNT")
    top=math.ceil(n*.2)
    require(all(set(r)=={"stock_id","score","rank","research_top20"}
        and type(r["score"]) in (int,float) and math.isfinite(r["score"])
        and type(r["rank"]) is int and r["rank"]==j+1
        and r["research_top20"] is (j<top)
        and isinstance(r["stock_id"],str) and len(r["stock_id"])==4
        and r["stock_id"].isascii() and r["stock_id"].isdigit()
        and r["stock_id"] not in ("1589","1808") for j,r in enumerate(rows)),"SCORE_SCHEMA")
    require(len({r["stock_id"] for r in rows})==n
        and rows==sorted(rows,key=lambda r:(-r["score"],r["stock_id"])),"SCORE_ORDER")
    selected=[{"stock_id":r["stock_id"],"rank":r["rank"],"score":r["score"]} for r in rows[:top]]
    return {"market":cohort["market"],"signal_date":cohort["date"],"horizon":h,
        "cohort_rows":n,"score_rows_sha256":v.a.digest(rows),
        "source_feature_sha256":cohort["source_feature_sha256"],
        "selection_count":top,"selected":selected,"selected_sha256":v.a.digest(selected),
        "primary_stride_arm":i%(h+1)==0,
        "entry_session_offset":1,"endpoint_session_offset":h,
        "entry_date_candidate":days[i+1] if i+1<len(days) else None,
        "endpoint_date_candidate":days[i+h] if i+h<len(days) else None,
        "status":"PENDING_ENDPOINT_CALENDAR_AND_EXECUTION_EVIDENCE",
        "settled":False,"net_return":None,"missing_outcome_policy":"WINDOW_NET_UNKNOWN_NO_IMPUTATION"}

def build(inference,replayed):
    require(v.a.digest(inference)==v.a.digest(replayed),"EXACT_INFERENCE_REPLAY")
    require(inference["status"]=="V113D6_POST_CUTOFF_HISTORICAL_INFERENCE_COMPLETE"
        and inference["feature_report_sha256"]==d.FEATURE_SHA
        and inference["frozen_artifact_sha256"]==v.ARTIFACT_SHA
        and inference["training_cutoff"]==d.CUTOFF
        and inference["latest_historical_signal_date"]==ASOF
        and inference["signal_dates_after_training_cutoff"] is True
        and inference["scored_feature_rows"]==7123 and inference["score_rows"]==14246
        and inference["latest_cohort_rows"]==1414 and inference["historical_replay_only"] is True
        and inference["independent_out_of_sample_performance_verified"] is False
        and inference["historical_availability_verified"] is False
        and inference["eligible_roster_verified"] is False
        and inference["prospective_protocol_activated"] is False
        and inference["trade_authorized"] is False and inference["model_release"]=="BLOCKED"
        and all(type(inference[k]) is int and inference[k]==0 for k in d.ZERO),"INFERENCE_SCOPE")
    require(v.a.digest(PROTOCOL)==v.b.PROTOCOL_SHA
        and PROTOCOL["fixed_horizon_endpoint"]=="signal_index_plus_horizon_close"
        and PROTOCOL["schedule_stride"]=="horizon_plus_one_reference_sessions"
        and PROTOCOL["slippage_bps_sensitivity"]==[10,25,50],"PROTOCOL_PIN")
    cohorts=inference["cohorts"]
    require([(g["market"],g["date"],g["cohort_rows"]) for g in cohorts]==
        [(d.a.MARKETS[i%2],d.DATES[i//2],d.COUNTS[i]) for i in range(10)],"COHORT_ROSTER")
    windows=[plan_window(g,h,d.DATES) for g in cohorts for h in (5,20)]
    primary=[g for g in windows if g["primary_stride_arm"]]
    n=sum(g["selection_count"] for g in windows)
    np=sum(g["selection_count"] for g in primary)
    require(len(windows)==20 and len(primary)==4 and n==2856 and np==576
        and all(g["endpoint_date_candidate"] is None for g in windows),"REGISTRY_CONSERVATION")
    return {"status":"V113E_HISTORICAL_SETTLEMENT_REGISTRY_READY",
        "inference_report_sha256":INFERENCE_SHA,"feature_report_sha256":d.FEATURE_SHA,
        "frozen_artifact_sha256":v.ARTIFACT_SHA,"protocol_sha256":v.b.PROTOCOL_SHA,
        "observation_cutoff":ASOF,"observed_candidate_sessions":list(d.DATES),
        "exact_inference_replay":True,"windows":windows,"windows_sha256":v.a.digest(windows),
        "research_windows":20,"primary_nonoverlapping_windows":4,
        "selected_research_paths":n,"primary_selected_paths":np,
        "overlapping_diagnostics_not_independent":True,"entry_date_candidates_known":sum(
            g["entry_date_candidate"] is not None for g in windows),
        "endpoint_dates_known":0,"settled_windows":0,"settled_paths":0,
        "slippage_bps_sensitivity":[10,25,50],"primary_slippage_bps":25,
        "actual_transaction_costs_verified":False,"official_calendar_verified":False,
        "historical_availability_verified":False,"eligible_roster_verified":False,
        "corporate_action_coverage_verified":False,"independent_timestamp_verified":False,
        "prospective_protocol_activated":False,"historical_replay_only":True,
        "profitability_verified":False,"historical_archives_opened":0,"real_vaults_opened":0,
        **{k:0 for k in d.ZERO},"trade_authorized":False,"model_release":"BLOCKED"}

def run(inference_path,features,artifact):
    r=v.c.b.a.pinned(inference_path,INFERENCE_SHA,16*1024*1024)
    return build(r,d.run(features,artifact))

def main():
    p=argparse.ArgumentParser(description=__doc__)
    for name in ("root","inference","features","artifact","output"):
        p.add_argument("--"+name,type=Path,required=True)
    x=p.parse_args();root=x.root.absolute();out=x.output.absolute()
    inputs=[q.absolute() for q in (x.inference,x.features,x.artifact)]
    require(all(q.parent==root for q in inputs+[out])
        and not any(v.p._is_reparse(q) or not q.is_dir() or (q/".git").exists() for q in (root,*root.parents))
        and not any(v.p._is_reparse(q) for q in inputs)
        and out.suffix==".json" and not out.exists() and not out.is_symlink(),"PRIVATE_SCOPE")
    r=run(*inputs)
    raw=d.a.e.t.json_bytes(r);require(len(raw)<=4*1024*1024,"OUTPUT_SIZE")
    d.a.e.t.write_once(out,raw)
    print(json.dumps({**r,"windows":[{k:z for k,z in g.items() if k!="selected"} for g in r["windows"]],
        "report_sha256":hashlib.sha256(raw).hexdigest()},indent=2,allow_nan=False))
    print(out)

if __name__=="__main__":main()
