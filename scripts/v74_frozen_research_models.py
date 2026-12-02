"""Freeze reproducible V70/V71 research coefficients, not a deployed model.
No predictions for actual securities, no new factor admission, no trading.
"""
import argparse
import hashlib
import hmac
import json
from datetime import datetime,timezone
from pathlib import Path
import numpy as np
from scripts import v70_net_win_classification as cls
from scripts import v71_cost_aware_payoff_research as reg
from scripts.v67_validation_research_bounds import read_local,require
from scripts.v51_expanded_chip_fixed_research import Panel,TOTAL,FEATURE_SHA
from scripts.v51_expanded_chip_join import run as join_run
from scripts.v51_issuer_depth import load_frozen_calendar
from scripts.v51_continuation_seed import _is_reparse,read_bounded,secret_from_key
from scripts.v51_next_lagged_chip import seal,open_state,MAX_STATE
from scripts.v51_daily_bundle import file_meta

V71="v71-local-acceptance-20261202-160305-844.json"
V71_SHA="0610d9ce0fd61dd6932768aac4e784354061aadabbc01908e008f7e4a92ba35f"
SCHEMA="V74_FROZEN_RESEARCH_MODELS_V1"
MODES=("logistic15","linear15","quadratic135")
KEYS={(h,m) for h in (5,20) for m in MODES}
COUNTS=("training_rows","training_dates","last_training_exit","calibration_rows",
        "calibration_dates","first_calibration_signal","last_calibration_exit")

def sha(obj):
    return hashlib.sha256(json.dumps(obj,sort_keys=True,separators=(",",":"),allow_nan=False).encode()).hexdigest()

def key(secret):
    return hmac.digest(secret,b"V74 frozen research coefficients v1","sha256")

def vector(v,n):
    require(isinstance(v,list) and len(v)==n and all(type(x) in (int,float) for x in v),"COEFFICIENT_SHAPE")
    a=np.asarray(v,float)
    require(np.isfinite(a).all(),"COEFFICIENT_FINITE")
    return a

def scalar(v):
    require(type(v) in (int,float) and np.isfinite(v),"COEFFICIENT_SCALAR")
    return float(v)

def unpack(p,mode,h):
    require(h in (5,20) and p["horizon"]==h and mode in MODES,"MODEL_ID")
    if mode=="logistic15":
        require(set(p)=={"horizon","cut","mu","std","beta","offset"} and p["cut"]==cls.CUTOFF,"MODEL_SCHEMA")
        mu,std,b=(vector(p[k],n) for k,n in (("mu",15),("std",15),("beta",16)))
        model=(mu,std,b,0)
    else:
        require(set(p)=={"horizon","mode","cutoff","lambda","parameters","offset"}
                and p["mode"]==mode and p["cutoff"]==reg.CUTOFF and p["lambda"]==reg.LAMBDA,"MODEL_SCHEMA")
        d=15 if mode=="linear15" else 135
        require(isinstance(p["parameters"],list) and len(p["parameters"])==4,"MODEL_PARAMETERS")
        mu,std,w=(vector(v,d) for v in p["parameters"][:3])
        model=(mu,std,w,scalar(p["parameters"][3]))
    require(np.all(std>0),"MODEL_SCALE")
    return model,scalar(p["offset"])

def score_ranked(record,x):
    """Internal numerical replay only; caller must supply a complete ranked cohort."""
    x=np.asarray(x,float)
    require(x.ndim==2 and x.shape[1]==15 and len(x)>=10 and np.isfinite(x).all()
            and np.all(np.abs(x)<=1),"RANKED_INPUT")
    p=record["parameters"]
    require(sha(p)==record["coefficient_sha256"],"COEFFICIENT_DIGEST")
    m=record["model"]
    model,offset=unpack(p,m,record["horizon"])
    if m=="logistic15":
        return cls.sigmoid(cls.logits(model,x)+offset)
    return reg.predict(model,x,m)+offset

def make_record(h,mode,p,counts,prior):
    d=sha(p)
    require(len(prior)==2 and all(r["coefficient_sha256"]==d and
            all(r[k]==counts[k] for k in COUNTS) for r in prior),"COEFFICIENT_OR_TRAINING_DRIFT:"+str(h)+":"+mode)
    unpack(p,mode,h)
    return {"horizon":h,"model":mode,"parameters":p,"coefficient_sha256":d,"sample_counts":counts}

def parents(root):
    a,da=read_local(root,reg.PARENT)
    b,db=read_local(root,V71)
    require(db==V71_SHA and b["v70_local_report_sha256"]==da,"PARENT_HASH")
    for p,status in ((a,"V70_NET_WIN_CLASSIFICATION_RESEARCH_COMPLETE"),(b,"V71_COST_AWARE_PAYOFF_RESEARCH_COMPLETE")):
        require(p["status"]==status and p["research_rows"]==TOTAL and p["research_dates"]==810
                and p["keyed_feature_sha256"]==FEATURE_SHA and p["training_cutoff"]==cls.CUTOFF
                and p["approved_training_rows"]==p["approved_total_return_rows"]==0
                and p["model_release"]=="BLOCKED" and p["trade_authorized"] is False,"PARENT_SCOPE")
    prior={}
    for p,kind in ((a,"logistic15"),(b,None)):
        for row in p["results"]:
            k=(row["horizon"],kind or row["model"],row["year"])
            require(k not in prior and k[:2] in KEYS and k[2] in (2025,2026),"PARENT_RESULTS")
            prior[k]=row
    require(set(prior)=={(h,m,y) for h,m in KEYS for y in (2025,2026)},"PARENT_COVERAGE")
    return prior,{"v70":da,"v71":db}

def counts(calendar,idx,cidx,n,nc,h,cut,start):
    require(max(idx)+h<cut<=min(cidx) and max(cidx)+h<start and
            (n,nc)==reg.EXPECTED[h],"MATURITY")
    return {"training_rows":n,"training_dates":len(idx),"last_training_exit":calendar[max(idx)+h],
            "calibration_rows":nc,"calibration_dates":len(cidx),
            "first_calibration_signal":calendar[min(cidx)],"last_calibration_exit":calendar[max(cidx)+h]}

def freeze(days,calendar,prior):
    cut=next(i for i,d in enumerate(calendar) if d>=cls.CUTOFF)
    start=next(i for i,d in enumerate(calendar) if d.startswith("2025"))
    records=[]
    for h in (5,20):
        x,y,idx=cls.samples(days,0,cut,h)
        model=cls.fit_logistic(x,y)
        n=len(y)
        del x,y
        x,y,cidx=cls.samples(days,cut,start,h)
        offset,base=cls.calibrate_offset(cls.logits(model,x),y)
        c=counts(calendar,idx,cidx,n,len(y),h,cut,start)
        p={"horizon":h,"cut":calendar[cut],"mu":model[0].tolist(),
           "std":model[1].tolist(),"beta":model[2].tolist(),"offset":offset}
        records.append(make_record(h,"logistic15",p,c,[prior[h,"logistic15",yr] for yr in (2025,2026)]))
        del x,y
        x,y,idx=reg.samples(days,0,cut,h)
        models={m:reg.fit(x,y,m) for m in reg.MODES}
        n=len(y)
        del x,y
        x,y,cidx=reg.samples(days,cut,start,h)
        c=counts(calendar,idx,cidx,n,len(y),h,cut,start)
        for m in reg.MODES:
            offset,base=reg.calibration(reg.predict(models[m],x,m),y)
            p={"horizon":h,"mode":m,"cutoff":reg.CUTOFF,"lambda":reg.LAMBDA,
               "parameters":[v.tolist() if isinstance(v,np.ndarray) else v for v in models[m]],"offset":offset}
            records.append(make_record(h,m,p,c,[prior[h,m,yr] for yr in (2025,2026)]))
        del x,y
    return records

def verify_bundle(obj,prior):
    require(obj["schema"]==SCHEMA and obj["feature_sha256"]==FEATURE_SHA
            and obj["model_release"]=="BLOCKED" and obj["trade_authorized"] is False
            and obj["research_only"] is True and obj["approved_training_rows"]==0
            and obj["extra_factor_count"]==0 and obj["real_security_predictions_issued"]==0,"BUNDLE_SCOPE")
    records=obj["models"]
    require(len(records)==6 and {(r["horizon"],r["model"]) for r in records}==KEYS,"BUNDLE_MODELS")
    fixture=np.linspace(-.9,.9,150).reshape(10,15)
    result=[]
    for r in records:
        h,m=r["horizon"],r["model"]
        expected=make_record(h,m,r["parameters"],r["sample_counts"],[prior[h,m,y] for y in (2025,2026)])
        require(r==expected,"BUNDLE_RECORD")
        p=score_ranked(r,fixture)
        require(p.shape==(10,) and np.isfinite(p).all(),"SYNTHETIC_SCORE")
        result.append({"horizon":h,"model":m,"coefficient_sha256":r["coefficient_sha256"],
                       "synthetic_score_sha256":sha(p.tolist())})
    return result

def run(root,supplement,archive_key,out):
    prior,hashes=parents(root)
    calendar=load_frozen_calendar(root,supplement)
    require(calendar[-1]=="2026-11-27","CALENDAR_END")
    panel=Panel(calendar)
    proof=join_run(root,calendar,archive_key,on_lag1=panel.receive)
    days,meta=panel.finish(proof)
    require(meta["research_rows"]==TOTAL and meta["keyed_feature_sha256"]==FEATURE_SHA
            and meta["small_cohort_excluded_rows"]==0,"PANEL_SCOPE")
    records=freeze(days,calendar,prior)
    del days,panel
    obj={"schema":SCHEMA,"created_at_utc":datetime.now(timezone.utc).isoformat(),
         "feature_sha256":FEATURE_SHA,"source_report_sha256":hashes,
         "feature_contract":"V51 adjusted technical12 + prior reference session normalized chip3; full daily cross-rank",
         "models":records,"extra_factor_count":0,"research_only":True,"approved_training_rows":0,
         "real_security_predictions_issued":0,"model_release":"BLOCKED","trade_authorized":False}
    checks=verify_bundle(obj,prior)
    secret=key(secret_from_key(archive_key))
    digest=seal(out,secret,obj)
    meta_file=file_meta(root,out,MAX_STATE+100)
    loaded=open_state(read_bounded(out,MAX_STATE+100),secret)
    require(meta_file["sha256"]==digest and loaded==obj and verify_bundle(loaded,prior)==checks,"READBACK_PARITY")
    return {"status":"V74_FROZEN_RESEARCH_MODELS_COMPLETE",**meta,"archive":meta_file,
            "source_report_sha256":hashes,"models":checks,"model_fit_runs":6,"calibration_fit_runs":6,
            "exact_prior_coefficient_digest_matches":6,"synthetic_score_readback_matches":6,
            "extra_factor_count":0,"no_model_or_threshold_selected":True,
            "actual_security_predictions_issued":0,"prospective_holdout_started":False,
            "historical_point_in_time_verified":False,"raw_price_not_total_return":True,
            "approved_training_rows":0,"approved_total_return_rows":0,"model_release":"BLOCKED",
            "trade_authorized":False,"http_requests":0,"production_neon_writes":0,"line_messages_sent":0}

def main():
    p=argparse.ArgumentParser(description=__doc__)
    for n in ("root","calendar-supplement","vault","output"):
        p.add_argument("--"+n,type=Path,required=True)
    a=p.parse_args()
    root,out=a.root.absolute(),a.output.absolute()
    require(out.parent==root and out.suffix==".v51seed"
            and not any(_is_reparse(x) or not x.is_dir() or (x/".git").exists()
                        for x in (root,*root.parents)),"PRIVATE_OUTPUT_PATH")
    from scripts.twse_archive_key_vault import load_archive_key_hex
    k=load_archive_key_hex(a.vault)
    try:
        result=run(root,a.calendar_supplement.absolute(),k,out)
    finally:
        del k
    print(json.dumps(result,indent=2,allow_nan=False))

if __name__=="__main__":
    main()
