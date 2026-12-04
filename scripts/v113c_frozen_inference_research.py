"""V113C: load pinned research parameters and replay a historical cohort.

No training or current predictions. Full frozen matrix is replayed for identity
and count verification; only the latest common historical cohort in the last
30 reference sessions is scored. No labels enter the scoring function.
"""
import argparse
from collections import defaultdict
import hashlib
import json
import math
import os
from pathlib import Path
import sys
import numpy as np
from scripts import v113b_frozen_base15_research as b
from scripts import v111_breakout_model_bridge as f

a=b.a;c=b.c;d=b.d;p=b.p;require=b.require
ARTIFACT_SHA="58b67cf90c9550e1547bb3db5cd34dda900af90704e34fdc15334a536eaa8f8b"
PARAM_PINS={5:"7f9f1ff62fb9059542cc0f9cfdf9df5d2f509e5e280bb55a46016fdd8ae9854b",
    20:"bacfe7de779748befbcfa208261a80c3a1777aaf1ff652eb98d72cf631ae6e74"}
TRAIN_COUNTS={5:1004561,20:981464}

def verify_artifact(r):
    require(r["status"]=="V113B_FROZEN_BASE15_RESEARCH_COMPLETE"
        and r["protocol_sha256"]==b.PROTOCOL_SHA
        and r["baseline_sha256"]==d.PARENT_SHA and r["audit_sha256"]==a.AUDIT_SHA
        and r["holding_sha256"]==a.HOLDING_SHA
        and r["matched_matrix_sha256"]==d.MATRIX_SHA
        and r["baseline_feature_sha256"]==c.FEATURE_SHA
        and r["historical_research_rows"]==c.TOTAL
        and r["training_cutoff"]==a.CUTOFF.isoformat()
        and r["feature_names"]==list(c.NAMES)
        and r["feature_schema_sha256"]==a.digest(list(c.NAMES))
        and r["rank_preprocessing"]=="centered_midrank_within_market_date_before_label_filter"
        and r["model"]=="base15" and r["ridge_lambda"]==2
        and r["baseline_2026_windows_replayed"]==92
        and r["research_only"] is True and r["model_selected"] is False
        and r["historical_availability_verified"] is False
        and r["historical_roster_verified"] is False
        and r["survivorship_bias_present"] is True
        and r["raw_price_labels_only"] is True
        and r["prospective_protocol_activated"] is False
        and r["trade_authorized"] is False and r["model_release"]=="BLOCKED"
        and all(type(r[k]) is int and r[k]==0 for k in ("prospective_predictions",
            "actual_predictions_issued","approved_training_rows","approved_total_return_rows",
            "production_neon_writes","line_messages_sent","orders_submitted")),"ARTIFACT_SCOPE")
    require([m["horizon"] for m in r["models"]]==[5,20],"HORIZON_ROSTER")
    models={}
    for m in r["models"]:
        h=m["horizon"]
        require(m["training_rows"]==TRAIN_COUNTS[h] and m["last_training_exit"]==r["training_cutoff"]
            and m["roundtrip_exact"] is True and m["roundtrip_probe_rows"]==1000
            and a.digest(m["parameters"])==m["parameter_sha256"]==PARAM_PINS[h],"PARAMETER_PIN")
        b.decode_model(m["parameters"])
        models[h]=m["parameters"]
    return models

def load(path):
    r=c.b.a.pinned(path,ARTIFACT_SHA,b.MAX_ARTIFACT)
    models=verify_artifact(r)
    require(r["python_version"]==sys.version.split()[0] and r["numpy_version"]==np.__version__,
        "RESEARCH_RUNTIME_VERSION")
    mods=(b,a,c,d,sys.modules[c.cross_rank.__module__])
    hashes={Path(m.__file__).name:hashlib.sha256(Path(m.__file__).read_bytes()).hexdigest() for m in mods}
    require(hashes==r["selected_source_sha256"],"RESEARCH_SOURCE_PIN")
    return r,models

def infer_cohort(market,day,ids,matrix,models):
    """A single caller-supplied raw feature cohort, no outcome argument."""
    require(market in c.MARKETS and isinstance(day,str)
        and a.date.fromisoformat(day).isoformat()==day and day<=a.CUTOFF.isoformat(),"HISTORICAL_SCOPE")
    ids=list(ids)
    require(10<=len(ids)<=10000 and all(isinstance(s,str) and len(s)==4 and s.isascii()
        and s.isdigit() and s not in ("1589","1808") for s in ids)
        and len(set(ids))==len(ids),"COHORT_KEYS")
    raw=np.asarray(matrix,dtype=float)
    require(raw.shape==(len(ids),15) and np.isfinite(raw).all() and set(models)=={5,20},"COHORT_VECTOR")
    order=sorted(range(len(ids)),key=lambda j:ids[j])
    ids=[ids[j] for j in order];raw=raw[order]
    ranked=c.cross_rank(raw)
    results={}
    for h in c.HORIZONS:
        scores=b.score_ranked(ranked,models[h])
        ix=np.argsort(-scores,kind="stable")
        count=math.ceil(len(ids)*.2)
        results[str(h)]=[{"stock_id":ids[j],"score":float(scores[j]),"rank":n+1,
            "research_top20":n<count} for n,j in enumerate(ix)]
    return {"market":market,"date":day,"cohort_rows":len(ids),
        "feature_cohort_sha256":a.digest([[s,*x] for s,x in zip(ids,raw.tolist(),strict=True)]),
        "ranked_matrix_sha256":hashlib.sha256(np.ascontiguousarray(ranked,dtype="<f8").tobytes()).hexdigest(),
        "scores":results,"historical_availability_verified":False,
        "eligible_roster_verified":False,"historical_replay_only":True}

class RawPanel(f.KeyPanel):
    def __init__(self,cal,context):
        super().__init__(cal,context,cal[-30:])
        self.raw=defaultdict(list)
    def receive(self,m,s,day,source,x,y):
        super().receive(m,s,day,source,x,y)
        if day in self.dates and (m,day) in self.market:
            self.raw[self.pos[day],m].append(list(x))

def run(root,supplement,key,dual_path,baseline_path,artifact_path):
    artifact,models=load(artifact_path)
    baseline=c.b.a.pinned(baseline_path,d.PARENT_SHA,16*1024*1024)
    require(baseline["status"]=="V111C_BASELINE_MARKET_RESEARCH_COMPLETE"
        and baseline["matched_rows"]==c.TOTAL and baseline["matched_matrix_sha256"]==d.MATRIX_SHA,
        "BASELINE_GATE")
    cal=list(c.load_frozen_calendar(root,supplement))
    require(len(cal)==1216 and a.digest(cal)==artifact["calendar_sha256"],"CALENDAR_PIN")
    dual=c.b.a.o.a.gate(dual_path)
    panel=RawPanel(cal,c.market_context(dual["rows"],cal))
    proof=c.join_run(root,cal,key,on_lag1=panel.receive)
    days,summary=panel.finish(proof)
    require(panel.matrix_sha.hexdigest()==d.MATRIX_SHA and summary==baseline["markets"],"MATRIX_PARITY")
    common=[i for i in range(len(cal)-30,len(cal)) if all((i,m) in days for m in c.MARKETS)]
    require(bool(common),"NO_COMMON_COHORT")
    i=max(common);cohorts=[]
    for m in c.MARKETS:
        ids=panel.keys[i,m];raw=panel.raw[i,m];z=days[i,m]
        require(ids==sorted(set(ids)) and len(ids)==len(z)==len(raw),"STOCK_KEYS")
        row=infer_cohort(m,cal[i],ids,raw,models)
        for h in c.HORIZONS:
            expected=b.score_ranked(z[:,:15],models[h])
            lookup={r["stock_id"]:r["score"] for r in row["scores"][str(h)]}
            require(np.array_equal(expected,np.asarray([lookup[s] for s in ids])),"INFERENCE_PARITY")
        cohorts.append(row)
    return {"status":"V113C_HISTORICAL_INFERENCE_REPLAY_COMPLETE",
        "frozen_artifact_sha256":ARTIFACT_SHA,"protocol_sha256":b.PROTOCOL_SHA,
        "matched_matrix_sha256":d.MATRIX_SHA,"historical_research_rows":c.TOTAL,
        "historical_signal_date":cal[i],"training_cutoff":artifact["training_cutoff"],
        "cohorts":cohorts,"scored_feature_rows":sum(x["cohort_rows"] for x in cohorts),
        "horizons":list(c.HORIZONS),"rank_and_score_parity":True,"model_fit_runs":0,
        "historical_replay_only":True,"scores_are_out_of_sample":False,
        "historical_availability_verified":False,"eligible_roster_verified":False,
        "full_executable_dependency_manifest_verified":False,
        "prospective_protocol_activated":False,"prospective_predictions":0,"actual_predictions_issued":0,
        "approved_training_rows":0,"approved_total_return_rows":0,"http_requests":0,
        "production_neon_writes":0,"line_messages_sent":0,"orders_submitted":0,
        "trade_authorized":False,"model_release":"BLOCKED"}

def main():
    ap=argparse.ArgumentParser(description=__doc__)
    for k in ("root","calendar-supplement","vault","dual","baseline","artifact","output"):
        ap.add_argument("--"+k,type=Path,required=True)
    x=ap.parse_args();root=x.root.absolute();out=x.output.absolute()
    require(all(q.absolute().parent==root for q in (x.calendar_supplement,x.dual,x.baseline,x.artifact,out))
        and not any(p._is_reparse(q) or not q.is_dir() or (q/".git").exists() for q in (root,*root.parents))
        and out.suffix==".json" and not out.exists() and not out.is_symlink(),"PRIVATE_SCOPE")
    from scripts.twse_archive_key_vault import load_archive_key_hex
    key=load_archive_key_hex(x.vault)
    try:r=run(root,x.calendar_supplement.absolute(),key,x.dual.absolute(),x.baseline.absolute(),x.artifact.absolute())
    finally:del key
    raw=(json.dumps(r,ensure_ascii=False,sort_keys=True,indent=2,allow_nan=False)+"\n").encode("utf-8")
    require(len(raw)<=4*1024*1024,"OUTPUT_SIZE")
    with out.open("xb") as dst:dst.write(raw);dst.flush();os.fsync(dst.fileno())
    require(out.read_bytes()==raw,"OUTPUT_READBACK")
    print(json.dumps({**r,"cohorts":[{k:v for k,v in z.items() if k!="scores"} for z in r["cohorts"]],
        "research_report_sha256":hashlib.sha256(raw).hexdigest()},ensure_ascii=False,indent=2,allow_nan=False))
    print(out)

if __name__=="__main__":main()
