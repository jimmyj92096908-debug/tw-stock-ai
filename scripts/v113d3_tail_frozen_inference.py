"""V113D.3: score pinned tail feature extension without opening historical archives.

Historical diagnostic only. No labels, refitting, current predictions or external writes.
"""
import argparse
import hashlib
import json
from pathlib import Path
from scripts import v113d2_tail_factor_extension as e

v=e.v;require=e.require
FEATURE_SHA="1962ec6f87b5d9f906c86668437924f3be2b173bd11ae44d750f20632eae946d"
COUNTS=(932,526,932,527,930,529,930,530,930,534)
TECH=(932,584,932,584,932,583,932,583,932,583)
CHIP=(942,531,942,532,940,534,940,535,940,539)
GROUP_PINS=(
"0f8da3d756032e304b27a5807e02dc6f501ba5fb17526d7aab155e3320feaaa3",
"02925ac45c58ae8a1d0c5d930021c9b49f7bbdf21a04e33bc85eef0687110160",
"02187f76cc4d44d743d9fdc25172bd386c532b5db06719686424827622edebd9",
"1803b272055bb39e10d3525d2c2b63f03acc3ad59fed8637c83cd72f1c508cb0",
"7801f3afb7a81c1b506375ccb1b3fef7e4f0278cf1166251defab6781c93bc7b",
"0d499c115f216f4e55ff38ea6cfa6e835db8e2feb65711f952f16ae7c8b5bd02",
"51f74ac635e5bb387ffd5a3c89359b5bb233ea544e02a0d01d84b23785bfe408",
"a31454efa5f269c5cb2f2fe92a2f432464101913a0c12957ce72b648ed166a46",
"6d36b1e412b11e8b49817793c237bd9adc962cead41f21e6e45f63a2816f64e8",
"033efaed1a5cf04c79a27a83d9283c4c30587217da8d97f440a5ef20295452eb")
ZERO=("model_fit_runs","actual_predictions_issued","approved_training_rows",
"approved_total_return_rows","http_requests","production_neon_writes","line_messages_sent","orders_submitted")

def validate(r):
    require(r["status"]=="V113D2_TAIL_FEATURE_EXTENSION_COMPLETE"
        and r["capture_sha256"]==e.CAPTURE_SHA and r["parent_sha256"]==e.t.PARENT_SHA
        and r["baseline_feature_sha256"]==v.c.FEATURE_SHA and r["baseline_research_rows"]==v.c.TOTAL
        and r["baseline_unchanged"] is True and r["added_feature_rows"]==7300
        and r["combined_research_rows"]==1012364 and r["latest_common_feature_date"]=="2026-11-27"
        and r["new_signal_dates"]==list(e.SIGNALS) and r["feature_names"]==list(v.c.NAMES)
        and r["new_group_count"]==len(r["groups"])==10
        and r["warmup_normalization_parity"] is True and r["label_filter_used_for_new_rows"] is False
        and r["historical_publication_time_verified"] is False and r["eligible_roster_verified"] is False
        and r["research_only"] is True and r["trade_authorized"] is False and r["model_release"]=="BLOCKED"
        and all(type(r[k]) is int and r[k]==0 for k in ZERO),"FEATURE_REPORT_SCOPE")
    return r["groups"]

def score_group(g,m,day,source,count,tech,chip,pin,models):
    require((g["market"],g["date"],g["chip_source_date"])==(m,day,source)
        and g["joined_feature_rows"]==len(g["rows"])==count
        and g["technical_rows"]==tech and g["normalized_prior_chip_rows"]==chip
        and g["feature_sha256"]==v.a.digest(g["rows"])==pin,"GROUP_PIN")
    require(all(set(row)=={"stock_id","features"} and isinstance(row["features"],list)
        and len(row["features"])==15 and all(type(x) in (int,float) for x in row["features"])
        for row in g["rows"]),"ROW_SCHEMA")
    ids=[row["stock_id"] for row in g["rows"]]
    require(ids==sorted(set(ids)),"ROW_ORDER")
    result=v.infer_cohort(m,day,ids,[row["features"] for row in g["rows"]],models)
    require(result["cohort_rows"]==count,"SCORE_COUNT")
    for h,rows in result["scores"].items():
        require(len(rows)==count and {x["stock_id"] for x in rows}==set(ids),"SCORE_ROSTER")
    return {**result,"source_feature_sha256":pin,"chip_source_date":source}

def run(feature_path,artifact_path):
    r=v.c.b.a.pinned(feature_path,FEATURE_SHA,16*1024*1024)
    groups=validate(r)
    artifact,models=v.load(artifact_path)
    out=[]
    for i,g in enumerate(groups):
        day=e.SIGNALS[i//2];source=e.t.DATES[i//2];m=e.MARKETS[i%2]
        out.append(score_group(g,m,day,source,COUNTS[i],TECH[i],CHIP[i],GROUP_PINS[i],models))
    require(sum(g["cohort_rows"] for g in out)==7300,"ROW_CONSERVATION")
    return {"status":"V113D3_TAIL_HISTORICAL_INFERENCE_COMPLETE",
        "feature_report_sha256":FEATURE_SHA,"frozen_artifact_sha256":v.ARTIFACT_SHA,
        "training_cutoff":artifact["training_cutoff"],"latest_historical_signal_date":e.SIGNALS[-1],
        "cohorts":out,"scored_feature_rows":7300,"score_rows":14600,
        "latest_cohort_rows":1464,"historical_replay_only":True,
        "scores_are_out_of_sample":False,"historical_availability_verified":False,
        "eligible_roster_verified":False,"full_executable_dependency_manifest_verified":False,
        "historical_archives_opened":0,"real_vaults_opened":0,
        "prospective_protocol_activated":False,"prospective_predictions":0,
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
    raw=e.t.json_bytes(r);require(len(raw)<=16*1024*1024,"OUTPUT_SIZE")
    e.t.write_once(out,raw)
    print(json.dumps({**r,"cohorts":[{k:z for k,z in g.items() if k!="scores"} for g in r["cohorts"]],
        "report_sha256":hashlib.sha256(raw).hexdigest()},indent=2,allow_nan=False))
    print(out)

if __name__=="__main__":main()
