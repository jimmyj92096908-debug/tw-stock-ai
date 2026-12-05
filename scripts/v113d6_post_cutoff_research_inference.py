"""V113D.6: fixed post-training-cutoff historical research replay.

Five explicitly pinned past sessions only. No new prediction, prospective
evidence, fit, order, network request or decrypted archive access.
"""
import argparse
import hashlib
import json
import math
from pathlib import Path
import numpy as np
from scripts import v113d52_pinned_vintage_replay as parent
from scripts import v113d3_tail_frozen_inference as old

a=parent.a;v=a.v;require=a.require
FEATURE_SHA="db3d5b3a9522701dc8824167bf1bbf113e8bf6c49cf6526abc60e0018467f6a9"
CUTOFF="2026-11-27"
DATES=a.DATES
LAGS=(CUTOFF,*DATES[:-1])
COUNTS=(901,531,901,528,900,525,898,525,894,520)
TECH=(903,583,903,581,903,579,901,578,899,577)
CHIP=(901,531,901,530,900,526,900,526,896,521)
PINS=(
"b3962ed735ade39991a7f1ec8b28f86c8db64b59f181b2abbcac1ae4d220979a",
"5352da8eee4d1c9153325cfbf805ff5f3ebe723b1416959cf0e11e0029decba0",
"e3a152e00ccb3c2761bdf94d27cb0aeed5751c9087d5f4c86701af586938ebfc",
"ae3912e923f2780128eeadad25d8ca91e80637afc3bc2c1c903cc4d104062fa6",
"4120f9a514d9fae18e1ce8f251daad14a44e0d882d8403422fbda8e09f70ea1e",
"5721e7d37debdba2a9d10a1d24be88e6335cf4a0f7d95bd3c45c1061c01f436b",
"c87700b7d56acb34a954b966744aae1fd92539909f1e36244d032bd5ee91a53d",
"8f3adda3731917d34b5adef62a510c43efb719ab4ffa035df37391c19607f9d1",
"0e884084933ae80bbda81975661aa272f3f7f5811197605743d1737da7f2828a",
"ff9dc4460705dc894ea842a0207e3817093190436361c8dbadc28803e635f2ba")
ZERO=(*old.ZERO,"prospective_predictions")

def validate_report(r):
    require(r["status"]=="V113D52_WEEK_OFFLINE_FEATURES_COMPLETE"
        and r["diagnostic_report_sha256"]==parent.DIAG_SHA
        and r["week_source_sha256"]==a.WEEK_SHA and r["prior_capture_sha256"]==a.e.CAPTURE_SHA
        and r["initial_seed_records_sha256"]==a.daily.SEED_PIN
        and r["initial_chip_ciphertext_sha256"]==a.daily.STATE_PIN
        and r["feature_names"]==list(v.c.NAMES)
        and r["initial_join_exact_match"] is True and r["initial_join_sha256"]==a.seed.JOIN_PIN
        and r["diagnostic_exact_replay"] is True and r["recovered_volume_difference_rows"]==74
        and r["initial_price_vintage"]=="ORIGINAL_HASH_PINNED"
        and r["source_vintage_selected_for_historical_replay_only"] is True
        and r["recovered_vintage_overwritten"] is False and r["source_candidates_replayed"]==45
        and r["previous_feature_cutoff"]==CUTOFF and r["latest_common_feature_date"]==DATES[-1]
        and r["feature_rows"]==7123 and r["group_count"]==len(r["groups"])==10
        and r["continuation_roster_only"] is True and r["new_listings_not_added"] is True
        and r["observed_actions_quarantined"] is True and r["no_missing_day_imputation"] is True
        and r["historical_publication_time_verified"] is False
        and r["eligible_roster_verified"] is False and r["corporate_action_coverage_verified"] is False
        and r["independent_calendar_verified"] is False and r["full_snapshot_reopened"] is False
        and r["trade_authorized"] is False and r["model_release"]=="BLOCKED"
        and all(type(r[k]) is int and r[k]==0 for k in ZERO),"FEATURE_REPORT_SCOPE")
    require([x["date"] for x in r["sessions"]]==list(DATES)
        and [x["joined_rows"] for x in r["sessions"]]==[1432,1429,1425,1423,1414],
        "SESSION_COUNTS")
    return r["groups"]

def score_matrix(ids,matrix,models):
    # Same numerical operations and canonical order as V113C, but no date
    # substitution or modification of its pre-cutoff historical entry point.
    ids=list(ids)
    require(10<=len(ids)<=10000 and all(isinstance(s,str) and len(s)==4
        and s.isascii() and s.isdigit() and s not in ("1589","1808") for s in ids)
        and ids==sorted(set(ids)),"COHORT_KEYS")
    raw=np.asarray(matrix,dtype=float)
    require(raw.shape==(len(ids),15) and np.isfinite(raw).all() and set(models)=={5,20},"COHORT_VECTOR")
    ranked=v.c.cross_rank(raw)
    out={}
    for h in v.c.HORIZONS:
        scores=v.b.score_ranked(ranked,models[h])
        require(scores.shape==(len(ids),) and np.isfinite(scores).all(),"SCORE_VECTOR")
        ix=np.argsort(-scores,kind="stable")
        top=math.ceil(len(ids)*.2)
        out[str(h)]=[{"stock_id":ids[j],"score":float(scores[j]),"rank":n+1,
            "research_top20":n<top} for n,j in enumerate(ix)]
    return {"cohort_rows":len(ids),"feature_cohort_sha256":v.a.digest(
        [[s,*x] for s,x in zip(ids,raw.tolist(),strict=True)]),
        "ranked_matrix_sha256":hashlib.sha256(np.ascontiguousarray(ranked,dtype="<f8").tobytes()).hexdigest(),
        "scores":out}

def score_group(g,m,day,source,count,tech,chip,pin,models):
    require(m in a.MARKETS and day in DATES and source==LAGS[DATES.index(day)]
        and CUTOFF<day,"POST_CUTOFF_SCOPE")
    require((g["market"],g["date"],g["chip_source_date"])==(m,day,source)
        and g["joined_feature_rows"]==len(g["rows"])==count
        and g["technical_rows"]==tech and g["normalized_prior_chip_rows"]==chip
        and count<=min(tech,chip) and g["feature_sha256"]==v.a.digest(g["rows"])==pin,"GROUP_PIN")
    require(all(set(row)=={"stock_id","features"} and isinstance(row["features"],list)
        and len(row["features"])==15 and all(type(x) in (int,float) for x in row["features"])
        for row in g["rows"]),"ROW_SCHEMA")
    result=score_matrix([row["stock_id"] for row in g["rows"]],
        [row["features"] for row in g["rows"]],models)
    return {**result,"market":m,"date":day,"chip_source_date":source,"source_feature_sha256":pin,
        "historical_replay_only":True,"historical_availability_verified":False,"eligible_roster_verified":False}

def run(features,artifact_path):
    r=v.c.b.a.pinned(features,FEATURE_SHA,16*1024*1024)
    groups=validate_report(r)
    artifact,models=v.load(artifact_path)
    require(artifact["training_cutoff"]==CUTOFF,"TRAINING_CUTOFF")
    out=[]
    for i,g in enumerate(groups):
        out.append(score_group(g,a.MARKETS[i%2],DATES[i//2],LAGS[i//2],
            COUNTS[i],TECH[i],CHIP[i],PINS[i],models))
    n=sum(z["cohort_rows"] for z in out)
    scores=sum(len(rows) for z in out for rows in z["scores"].values())
    require(n==7123 and scores==14246,"SCORE_CONSERVATION")
    return {"status":"V113D6_POST_CUTOFF_HISTORICAL_INFERENCE_COMPLETE",
        "feature_report_sha256":FEATURE_SHA,"frozen_artifact_sha256":v.ARTIFACT_SHA,
        "training_cutoff":CUTOFF,"latest_historical_signal_date":DATES[-1],
        "signal_dates_after_training_cutoff":True,"cohorts":out,"scored_feature_rows":n,
        "score_rows":scores,"latest_cohort_rows":1414,"historical_replay_only":True,
        "independent_out_of_sample_performance_verified":False,
        "historical_availability_verified":False,"eligible_roster_verified":False,
        "full_executable_dependency_manifest_verified":False,"prospective_protocol_activated":False,
        "historical_archives_opened":0,"real_vaults_opened":0,
        **{k:0 for k in ZERO},"trade_authorized":False,"model_release":"BLOCKED"}

def main():
    p=argparse.ArgumentParser(description=__doc__)
    for name in ("root","features","artifact","output"):p.add_argument("--"+name,type=Path,required=True)
    x=p.parse_args();root=x.root.absolute();out=x.output.absolute()
    require(all(q.absolute().parent==root for q in (x.features,x.artifact,out))
        and not any(v.p._is_reparse(q) or not q.is_dir() or (q/".git").exists() for q in (root,*root.parents))
        and not any(v.p._is_reparse(q.absolute()) for q in (x.features,x.artifact))
        and out.suffix==".json" and not out.exists() and not out.is_symlink(),"PRIVATE_SCOPE")
    r=run(x.features.absolute(),x.artifact.absolute())
    raw=a.e.t.json_bytes(r);require(len(raw)<=16*1024*1024,"OUTPUT_SIZE")
    a.e.t.write_once(out,raw)
    print(json.dumps({**r,"cohorts":[{k:z for k,z in g.items() if k!="scores"} for g in r["cohorts"]],
        "report_sha256":hashlib.sha256(raw).hexdigest()},indent=2,allow_nan=False))
    print(out)

if __name__=="__main__":main()
