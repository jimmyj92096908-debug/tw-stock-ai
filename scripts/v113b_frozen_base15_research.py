"""V113B: freeze two retrospective Base15 ridge parameter sets.

Replays the pinned research matrix and 2026 baseline metrics before fitting
through the frozen calendar cutoff. The JSON is research-only; no formal
feature admission, prospective inference or independent timestamp claim.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import sys
import numpy as np
from scripts import v113a_prospective_release_gate as a

c=a.c
d=a.e.d
p=a.p
require=a.require
PROTOCOL_SHA="fefa532737f7f0061a489221a8faa3bef58cf43f90decca6ac4d8582bca1df85"
MAX_ARTIFACT=1024*1024

def encode_model(model):
    mu,sd,w,intercept=model
    return {"mean":mu.tolist(),"scale":sd.tolist(),"coefficients":w.tolist(),
        "intercept":float(intercept)}

def decode_model(obj):
    require(set(obj)=={"mean","scale","coefficients","intercept"},"MODEL_KEYS")
    for k in ("mean","scale","coefficients"):
        require(isinstance(obj[k],list) and len(obj[k])==15 and
            all(type(x) in (int,float) for x in obj[k]),"MODEL_VECTOR")
    require(type(obj["intercept"]) in (int,float),"INTERCEPT")
    mu,sd,w=(np.asarray(obj[k],dtype=float) for k in ("mean","scale","coefficients"))
    intercept=float(obj["intercept"])
    require(all(np.isfinite(x).all() for x in (mu,sd,w)) and np.isfinite(intercept)
        and (sd>0).all(),"MODEL_FINITE")
    return mu,sd,w,intercept

def score_ranked(matrix,obj):
    """Only accepts already cross-ranked research vectors, not raw features."""
    x=np.asarray(matrix,dtype=float)
    require(x.ndim==2 and x.shape[1]==15 and len(x)>0 and
        np.isfinite(x).all() and (np.abs(x)<=1).all(),"RANKED_INPUT")
    mu,sd,w,b=decode_model(obj)
    z=(x-mu)/sd@w+b
    require(np.isfinite(z).all(),"SCORE_FINITE")
    return z

def fit_cutoff(days,cal,h,cutoff):
    require(type(h) is int and h in c.HORIZONS and type(cutoff) is int
        and 0<=cutoff<len(cal) and cal==sorted(set(cal)),"CUTOFF_SCOPE")
    col=21+c.HORIZONS.index(h)
    blocks=[];dates=set();digest=hashlib.sha256()
    for (i,m),z in sorted(days.items()):
        require(type(i) is int and 0<=i<len(cal) and m in c.MARKETS
            and z.ndim==2 and z.shape[1]==23 and np.isfinite(z[:,:15]).all()
            and (np.abs(z[:,:15])<=1).all() and not np.isinf(z[:,col]).any(),"PANEL_SCOPE")
        if i+h>cutoff:continue
        rows=z[np.isfinite(z[:,col])]
        if not len(rows):continue
        dates.add(i);blocks.append(rows)
        digest.update((cal[i]+"|"+m+"|"+str(len(rows))+"\n").encode("ascii"))
        digest.update(np.ascontiguousarray(rows[:,[*range(15),col]],dtype="<f8").tobytes())
    n=sum(map(len,blocks))
    require(n>=1000 and len(dates)>=60,"SAMPLE_GATE")
    train=np.concatenate(blocks)
    model=c.fit(train,h,15)
    obj=encode_model(model)
    loaded=json.loads(json.dumps(obj,allow_nan=False))
    probe=train[:min(1000,n),:15]
    original=(probe-model[0])/model[1]@model[2]+model[3]
    restored=score_ranked(probe,loaded)
    require(np.array_equal(original,restored),"PARAMETER_ROUNDTRIP")
    return {"horizon":h,"training_rows":n,"training_dates":len(dates),
        "last_training_signal":cal[max(dates)],"last_training_exit":cal[max(dates)+h],
        "training_matrix_sha256":digest.hexdigest(),"parameters":obj,
        "parameter_sha256":a.digest(obj),"roundtrip_probe_rows":len(probe),
        "roundtrip_exact":True}

def replay_2026(days,cal,baseline):
    start=next(i for i,day in enumerate(cal) if day.startswith("2026"))
    checked=0
    for h in c.HORIZONS:
        old=next(z for z in baseline["results"] if z["year"]=="2026" and z["horizon"]==h)
        train,dates,schedule=c.split(days,start,len(cal),h)
        require(sum(map(len,train))==old["training_rows"] and len(dates)==old["training_dates"]
            and cal[max(dates)+h]==old["last_training_exit"]
            and [cal[i] for i in schedule]==old["signal_dates"],"REPLAY_SPLIT")
        model=c.fit(np.concatenate(train),h,15)
        replay=[]
        for i in schedule:
            for m in c.MARKETS:
                if (i,m) not in days:continue
                z=days[i,m]
                metrics,_=d.evaluate(z,d.predict(z,model),h)
                replay.append({"date":cal[i],"market":m,**metrics})
        d.baseline_parity(replay,old["models"]["base15"]["windows"])
        checked+=len(replay)
    return checked

def run(root,supplement,key,dual_path,baseline_path,audit_path,holding_path):
    protocol=a.run(root,audit_path,holding_path)
    require(protocol["protocol_sha256"]==PROTOCOL_SHA,"PROTOCOL_PIN")
    baseline=c.b.a.pinned(baseline_path,d.PARENT_SHA,16*1024*1024)
    require(baseline["status"]=="V111C_BASELINE_MARKET_RESEARCH_COMPLETE"
        and baseline["matched_rows"]==c.TOTAL and baseline["matched_matrix_sha256"]==d.MATRIX_SHA
        and baseline["baseline_feature_sha256"]==c.FEATURE_SHA
        and baseline["model_release"]=="BLOCKED" and baseline["model_selected"] is False
        and baseline["approved_training_rows"]==0,"BASELINE_GATE")
    cal=list(c.load_frozen_calendar(root,supplement))
    require(len(cal)==1216 and cal[-1]==a.CUTOFF.isoformat(),"CALENDAR")
    dual=c.b.a.o.a.gate(dual_path)
    panel=c.Panel(cal,c.market_context(dual["rows"],cal))
    proof=c.join_run(root,cal,key,on_lag1=panel.receive)
    days,summary=panel.finish(proof)
    require(panel.matrix_sha.hexdigest()==d.MATRIX_SHA and summary==baseline["markets"],"MATRIX_PARITY")
    print("V113B PINNED MATRIX REPLAY PASS",flush=True)
    checked=replay_2026(days,cal,baseline)
    expected=sum(len(z["models"]["base15"]["windows"]) for z in baseline["results"] if z["year"]=="2026")
    require(checked==expected and checked>0 and sum(len(z["models"]["base15"]["windows"]) for z in baseline["results"])==188,"REPLAY_WINDOW_COUNT")
    models=[fit_cutoff(days,cal,h,len(cal)-1) for h in c.HORIZONS]
    source_hashes={}
    for mod in (sys.modules[__name__],a,c,d,sys.modules[c.cross_rank.__module__]):
        path=Path(mod.__file__)
        source_hashes[path.name]=hashlib.sha256(path.read_bytes()).hexdigest()
    return {"status":"V113B_FROZEN_BASE15_RESEARCH_COMPLETE","protocol_sha256":PROTOCOL_SHA,
        "baseline_sha256":d.PARENT_SHA,"audit_sha256":a.AUDIT_SHA,"holding_sha256":a.HOLDING_SHA,
        "matched_matrix_sha256":d.MATRIX_SHA,"baseline_feature_sha256":c.FEATURE_SHA,
        "historical_research_rows":c.TOTAL,"calendar_sha256":a.digest(cal),
        "training_cutoff":cal[-1],"reference_sessions":len(cal),
        "feature_names":list(c.NAMES),"feature_schema_sha256":a.digest(list(c.NAMES)),
        "model":"base15","ridge_lambda":2,"raw_label_clip":[-.5,.5],
        "rank_preprocessing":"centered_midrank_within_market_date_before_label_filter",
        "std_floor_rule":"std_below_1e-10_replaced_by_1",
        "models":models,"baseline_2026_windows_replayed":checked,"model_fit_runs":4,
        "python_version":sys.version.split()[0],"numpy_version":np.__version__,
        "selected_source_sha256":source_hashes,"full_executable_dependency_manifest_verified":False,
        "research_only":True,"historical_availability_verified":False,"historical_roster_verified":False,
        "survivorship_bias_present":True,"raw_price_labels_only":True,"model_selected":False,
        "prospective_protocol_activated":False,"prospective_predictions":0,"actual_predictions_issued":0,
        "approved_training_rows":0,"approved_total_return_rows":0,"http_requests":0,
        "production_neon_writes":0,"line_messages_sent":0,"orders_submitted":0,
        "trade_authorized":False,"model_release":"BLOCKED"}

def save_new(path,obj):
    raw=(json.dumps(obj,ensure_ascii=False,sort_keys=True,indent=2,allow_nan=False)+"\n").encode("utf-8")
    require(len(raw)<=MAX_ARTIFACT,"ARTIFACT_SIZE")
    with path.open("xb") as f:
        f.write(raw);f.flush();os.fsync(f.fileno())
    require(path.read_bytes()==raw,"ARTIFACT_READBACK")
    parsed=json.loads(raw)
    for m in parsed["models"]:
        decode_model(m["parameters"])
        require(a.digest(m["parameters"])==m["parameter_sha256"],"PARAMETER_PIN")
    return hashlib.sha256(raw).hexdigest()

def main():
    ap=argparse.ArgumentParser(description=__doc__)
    for k in ("root","calendar-supplement","vault","dual","baseline","audit","holding","output"):
        ap.add_argument("--"+k,type=Path,required=True)
    x=ap.parse_args();root=x.root.absolute();out=x.output.absolute()
    require(all(q.absolute().parent==root for q in (x.calendar_supplement,x.dual,x.baseline,x.audit,x.holding,out))
        and not any(p._is_reparse(q) or not q.is_dir() or (q/".git").exists() for q in (root,*root.parents))
        and out.suffix==".json" and not out.exists() and not out.is_symlink(),"PRIVATE_SCOPE")
    from scripts.twse_archive_key_vault import load_archive_key_hex
    key=load_archive_key_hex(x.vault)
    try:r=run(root,x.calendar_supplement.absolute(),key,x.dual.absolute(),x.baseline.absolute(),
        x.audit.absolute(),x.holding.absolute())
    finally:del key
    sha=save_new(out,r)
    print(json.dumps({**r,"models":[{k:v for k,v in z.items() if k!="parameters"} for z in r["models"]],
        "research_artifact_sha256":sha,"research_artifacts_written":1},ensure_ascii=False,indent=2,allow_nan=False))
    print(out)

if __name__=="__main__":main()
