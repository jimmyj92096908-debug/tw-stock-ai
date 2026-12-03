"""Matched retrospective 15/24-factor ridge comparison, never a release gate.
Freeze one V93 snapshot, replay every source and exact-key feature, then gate
fitting on training-date count and nonoverlapping evaluation windows.
"""
import argparse
from collections import defaultdict
import hashlib
import json
import math
from pathlib import Path
import numpy as np
from scripts import v93_refreshable_24_factor_overlap as refresh
from scripts.v51_integrated_ridge_research import cross_rank
from scripts.v51_paired_ridge_research import ic
from scripts.v51_adaptive_ridge_research import net
from scripts.v51_continuation_seed import _is_reparse
from scripts.v67_validation_research_bounds import require

MIN_TRAIN_DATES=60
MIN_TRAIN_ROWS=1000
MIN_EVAL_WINDOWS=5
MODELS={"base15":15,"expanded24":24}
HORIZONS=(5,20)
COSTS=(0,10,25,50)

class Matched:
    def __init__(self,cal):
        self.index={d:i for i,d in enumerate(cal)}
        self.groups=defaultdict(list)
        self.feature_sha=hashlib.sha256()
        self.label_sha=hashlib.sha256()
        self.previous=None
    def receive(self,m,s,d,source,x,y,v):
        k=(m,s,d)
        require(self.previous is None or self.previous<k,"MATCHED_ORDER")
        self.previous=k
        x=np.asarray(x,float)
        y=np.asarray(y,float)
        require(x.shape==(15,) and len(v)==9 and y.shape==(2,) and not np.isinf(y).any(),"MATCHED_VECTOR")
        a=np.concatenate((x,np.asarray(v,float)))
        require(np.isfinite(a).all(),"MATCHED_FINITE")
        line=json.dumps([m,s,d,source,x.tolist(),list(v)],separators=(",",":"),allow_nan=False)
        self.feature_sha.update((line+"\n").encode())
        line=json.dumps([m,s,d,[float(z) if np.isfinite(z) else None for z in y]],separators=(",",":"),allow_nan=False)
        self.label_sha.update((line+"\n").encode())
        self.groups[self.index[d]].append(np.concatenate((a,y)))
    def finish(self,report):
        days={i:np.stack(rows) for i,rows in sorted(self.groups.items())}
        t=report["totals"]
        require(sum(map(len,days.values()))==t["complete24"]
                and len(days)==report["complete24_signal_dates"]
                and self.feature_sha.hexdigest()==report["complete24_keyed_raw_feature_sha256"]
                and all(sum(int(np.isfinite(a[:,24+j]).sum()) for a in days.values())==t["finite_raw_label_"+str(h)]
                        for j,h in enumerate(HORIZONS)),"MATCHED_PARITY")
        require(all(len(a)>=10 for a in days.values()),"SMALL_MATCHED_COHORT")
        for a in days.values():
            a[:,:24]=cross_rank(a[:,:24])
        return days

def split(days,start,end,h):
    col=24+HORIZONS.index(h)
    train=[(i,a[np.isfinite(a[:,col])]) for i,a in sorted(days.items()) if i+h<start]
    train=[(i,a) for i,a in train if len(a)]
    schedule=[]
    for i in sorted(days):
        if start<=i and i+h<end and (not schedule or i>schedule[-1]+h):
            schedule.append(i)
    return train,schedule

def fit(train,h,width):
    col=24+HORIZONS.index(h)
    a=np.concatenate([a for _,a in train])
    x=a[:,:width]
    y=np.clip(a[:,col],-.5,.5)
    mu=x.mean(axis=0)
    std=x.std(axis=0)
    std=np.where(std<1e-10,1.,std)
    z=(x-mu)/std
    w=np.linalg.solve(z.T@z+2*np.eye(width),z.T@(y-y.mean()))
    require(np.isfinite(w).all(),"FIT_FINITE")
    return mu,std,w,float(y.mean())

def stats(values):
    a=np.asarray(values,float)
    wins=a[a>0]
    losses=a[a<0]
    return {"known":len(a),"wins":len(wins),"losses":len(losses),
            "zero":int((a==0).sum()),"win_rate":float(len(wins)/len(a)) if len(a) else None,
            "mean_net":float(a.mean()) if len(a) else None,
            "profit_factor":float(wins.sum()/-losses.sum()) if len(losses) else None,
            "payoff_ratio":float(wins.mean()/-losses.mean()) if len(wins) and len(losses) else None}

def compare(days,cal,start,end,h):
    col=24+HORIZONS.index(h)
    train,schedule=split(days,start,end,h)
    n=sum(len(a) for _,a in train)
    result={"training_dates":len(train),"training_rows":n,
            "last_training_exit":cal[train[-1][0]+h] if train else None,
            "scheduled_windows":len(schedule),"signal_dates":[cal[i] for i in schedule],
            "scheduled_label_rows":sum(int(np.isfinite(days[i][:,col]).sum()) for i in schedule),
            "label_eligible_windows":sum(int(np.isfinite(days[i][:,col]).sum())>=10 for i in schedule),
            "model_fit_runs":0}
    blockers=[]
    if len(train)<MIN_TRAIN_DATES or n<MIN_TRAIN_ROWS:
        blockers.append("INSUFFICIENT_TRAINING")
    if len(schedule)<MIN_EVAL_WINDOWS:
        blockers.append("INSUFFICIENT_NONOVERLAP_WINDOWS")
    if result["label_eligible_windows"]<MIN_EVAL_WINDOWS:
        blockers.append("INSUFFICIENT_LABEL_ELIGIBLE_WINDOWS")
    if blockers:
        return {**result,"status":"RESEARCH_SAMPLE_GATE_BLOCKED","blockers":blockers}
    models={name:fit(train,h,width) for name,width in MODELS.items()}
    records={}
    for name,width in MODELS.items():
        mu,std,w,b=models[name]
        pool={str(c):[] for c in COSTS}
        windows=[]
        for i in schedule:
            a=days[i]
            y=a[:,col]
            valid=np.isfinite(y)
            p=(a[:,:width]-mu)/std@w+b
            require(np.isfinite(p).all(),"PREDICTION_FINITE")
            selected=np.argsort(-p,kind="stable")[:math.ceil(len(p)*.2)]
            known=y[selected][valid[selected]]
            costs={str(c):[float(net(v,c)) for v in known] for c in COSTS}
            for c,vals in costs.items():
                pool[c].extend(vals)
            windows.append({"date":cal[i],"rows":len(a),"missing_labels":int((~valid).sum()),
                            "selected":len(selected),"selected_missing":len(selected)-len(known),
                            "rank_ic":ic(p[valid],y[valid]),
                            "complete_selected_window_net":{c:float(np.mean(v)) if len(known)==len(selected) else None
                                                            for c,v in costs.items()}})
        scores=[v["rank_ic"] for v in windows if v["rank_ic"] is not None]
        records[name]={"mean_rank_ic":float(np.mean(scores)) if scores else None,
                       "ic_windows":len(scores),"selected_known_only_costs":{c:stats(v) for c,v in pool.items()},
                       "windows":windows}
    pairs=list(zip(records["expanded24"]["windows"],records["base15"]["windows"],strict=True))
    def delta(a,b):
        v=[x-y for x,y in zip(a,b,strict=True) if x is not None and y is not None]
        return {"paired_windows":len(v),"mean":float(np.mean(v)) if v else None,
                "positive_windows":sum(x>0 for x in v)}
    return {**result,"status":"EXPLORATORY_COMPARISON_COMPLETE","model_fit_runs":2,"models":records,
            "paired_rank_ic_delta":delta([a["rank_ic"] for a,b in pairs],[b["rank_ic"] for a,b in pairs]),
            "paired_net_delta_complete_selected_windows":{str(c):delta(
                [a["complete_selected_window_net"][str(c)] for a,b in pairs],
                [b["complete_selected_window_net"][str(c)] for a,b in pairs]) for c in COSTS}}

def run(root,supplement,key_hex,parent):
    raw=refresh.V88.v85.safe_read(parent,16*1024**2)
    expected=json.loads(raw)
    require(expected["status"]=="V93_REFRESHABLE_24_FACTOR_OVERLAP_COMPLETE"
            and expected["approved_training_rows"]==0 and expected["model_release"]=="BLOCKED"
            and expected["trade_authorized"] is False,"V93_SCOPE")
    cal=list(refresh.V88.load_frozen_calendar(root,supplement))
    p=Matched(cal)
    report=refresh.run(root,supplement,key_hex,on_complete=p.receive)
    require(json.dumps(report,sort_keys=True,allow_nan=False)==json.dumps(expected,sort_keys=True,allow_nan=False),"V93_SNAPSHOT_PARITY")
    days=p.finish(report)
    results=[]
    for year in ("2025","2026"):
        start=next(i for i,d in enumerate(cal) if d.startswith(year))
        end=max(i for i,d in enumerate(cal) if d.startswith(year))+1
        for h in HORIZONS:
            results.append({"year":year,"horizon":h,**compare(days,cal,start,end,h)})
    return {"status":"V94_MATCHED_FACTOR_RESEARCH_COMPLETE","parent_sha256":hashlib.sha256(raw).hexdigest(),
            "complete24":report["totals"]["complete24"],"complete24_dates":len(days),
            "complete24_feature_sha256":p.feature_sha.hexdigest(),"raw_label_sha256":p.label_sha.hexdigest(),
            "min_training_dates":MIN_TRAIN_DATES,"min_training_rows":MIN_TRAIN_ROWS,
            "min_nonoverlap_eval_windows":MIN_EVAL_WINDOWS,"ridge_lambda":2,"results":results,
            "model_fit_runs":sum(r["model_fit_runs"] for r in results),
            "same_feature_cohort_and_cross_rank":True,"train_exit_strictly_before_test":True,
            "selected_known_only_metrics_not_portfolio_returns":True,"test_years_previously_examined":True,
            "true_prospective_holdout":False,"historical_publication_time_verified":False,
            "target_dates_roster_verified":False,"survivorship_bias_present":True,
            "raw_price_labels_only":True,"model_selected":False,"model_artifacts_persisted":0,
            "approved_training_rows":0,"approved_total_return_rows":0,"actual_predictions_issued":0,
            "model_release":"BLOCKED","trade_authorized":False,"http_requests":0,
            "production_neon_writes":0,"line_messages_sent":0}

def main():
    p=argparse.ArgumentParser(description=__doc__)
    for n in ("root","calendar-supplement","vault","parent-report","output"):
        p.add_argument("--"+n,type=Path,required=True)
    a=p.parse_args()
    root,parent,out=a.root.absolute(),a.parent_report.absolute(),a.output.absolute()
    require(parent.parent==root and parent.name.startswith("v93-overlap-") and parent.suffix==".json"
            and out.parent==root and out.name.startswith("v94-matched-") and out.suffix==".json"
            and not out.exists() and not out.is_symlink()
            and not any(_is_reparse(x) or not x.is_dir() or (x/".git").exists() for x in (root,*root.parents)),"PRIVATE_OUTPUT")
    from scripts.twse_archive_key_vault import load_archive_key_hex
    key=load_archive_key_hex(a.vault)
    try:
        report=run(root,a.calendar_supplement.absolute(),key,parent)
    finally:
        del key
    refresh.V88.v84.write_json(out,report)
    print(json.dumps(report,ensure_ascii=False,indent=2,allow_nan=False))
    print(out)

if __name__=="__main__":
    main()
