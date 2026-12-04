"""V111C: matched 15 vs 21-factor retrospective baseline, no sector dependency or release."""
import argparse
from array import array
from collections import Counter
import hashlib
import json
import math
from pathlib import Path
import numpy as np
from scripts import v111_tpex_classification_events as b
from scripts.v51_expanded_chip_fixed_research import TOTAL,COUNTS,FEATURE_SHA
from scripts.v51_expanded_chip_join import run as join_run
from scripts.v51_issuer_depth import load_frozen_calendar
from scripts.v51_institutional_daily_windows import update_hash
from scripts.v51_integrated_ridge_research import cross_rank
from scripts.v51_paired_ridge_research import ic
from scripts.v51_adaptive_ridge_research import net
from scripts.v78_individual_factor_diagnostics import NAMES

p=b.p
require=b.require
EVENT_SHA="2bf35dff7c56276228d7309d6d76f5d8e209876e56f03afb6cc46b2567dc6cee"
HORIZONS=(5,20)
WINDOWS=("20","60","120")
MARKETS={"twse":"taiex_metrics","tpex":"otc_metrics"}
FIELDS=tuple(NAMES)+tuple(f"market_{w}_{k}" for w in WINDOWS for k in ("return_percent","above_ma"))
MODELS={"base15":15,"market21":21}
COSTS=(10,25,50)

def market_context(rows,cal):
    require([r["date"] for r in rows]==list(cal) and list(cal)==sorted(set(cal)),"MARKET_CALENDAR")
    result={}
    for r in rows:
        require(r["model_admitted"] is False and r["historical_available_at"] is None,"MARKET_SCOPE")
        for m,key in MARKETS.items():
            w=r[key]["windows"]
            require(set(w)==set(WINDOWS),"MARKET_WINDOWS")
            if any(w[z] is None for z in WINDOWS):continue
            values=[]
            for z in WINDOWS:
                v=w[z]
                require(type(v["above_ma"]) is bool and type(v["return_percent"]) in (float,int)
                    and math.isfinite(v["return_percent"]),"MARKET_VALUE")
                values.extend((float(v["return_percent"]),float(v["above_ma"])))
            result[m,r["date"]]=values
    return result

class Panel:
    def __init__(self,cal,market):
        self.cal=cal;self.pos={d:i for i,d in enumerate(cal)}
        self.market=market;self.groups={};self.counts=Counter()
        self.sha=hashlib.sha256();self.matrix_sha=hashlib.sha256();self.previous=None
    def receive(self,m,s,d,source,x,y):
        k=m,s,d;i=self.pos[d]
        require(m in MARKETS and s not in ("1589","1808") and
            (self.previous is None or self.previous<k) and i>=1 and source==self.cal[i-1],"LAG_IDENTITY")
        self.previous=k
        x=np.asarray(x,float);y=np.asarray(y,float)
        require(x.shape==(15,) and np.isfinite(x).all() and y.shape==(2,) and not np.isinf(y).any(),"VECTOR")
        update_hash(self.sha,[m,s,d,source,x.tolist()])
        self.counts[m,"base"]+=1
        for h,v in zip(HORIZONS,y):self.counts[m,"base"+str(h)]+=int(np.isfinite(v))
        context=self.market.get((m,d))
        if context is None:
            self.counts[m,"missing_market"]+=1;return
        update_hash(self.matrix_sha,[m,s,d,source,x.tolist(),context])
        self.groups.setdefault((i,m),array("d")).extend([*x,*context,*y])
        self.counts[m,"matched"]+=1
    def finish(self,proof,*,pinned=True):
        if pinned:
            r=next(s for s in proof["scenarios"] if s["lag_reference_sessions"]==1)
            require(self.sha.hexdigest()==r["keyed_feature_sha256"]==FEATURE_SHA and r["joined_rows"]==TOTAL
                and r["common_market_dates"]==790 and r["either_market_dates"]==810,"BASE_PARITY")
            for m,c in COUNTS.items():
                require(tuple(self.counts[m,k] for k in ("base","base5","base20"))==c,"LABEL_PARITY")
        days={};small=Counter()
        for (i,m),v in sorted(self.groups.items()):
            a=np.frombuffer(v,dtype=np.float64).reshape(-1,23)
            if len(a)<10:small[m]+=len(a);continue
            a[:,:15]=cross_rank(a[:,:15])
            days[i,m]=a
        summary={}
        for m in MARKETS:
            z=[a for (_,market),a in days.items() if market==m]
            count=sum(map(len,z))
            require(count+small[m]==self.counts[m,"matched"] and self.counts[m,"base"]==self.counts[m,"matched"]+self.counts[m,"missing_market"],"ROW_CONSERVATION")
            summary[m]={"baseline_rows":self.counts[m,"base"],"market_missing_rows":self.counts[m,"missing_market"],
                "small_cohort_rows":small[m],"matched_rows":count,"matched_dates":len(z),
                **{f"finite_raw_label_{h}":sum(int(np.isfinite(a[:,21+j]).sum()) for a in z)
                    for j,h in enumerate(HORIZONS)}}
        return days,summary

def split(days,start,end,h):
    col=21+HORIZONS.index(h)
    train=[a[np.isfinite(a[:,col])] for (i,m),a in sorted(days.items()) if i+h<start]
    train=[a for a in train if len(a)]
    train_dates={i for (i,m),a in days.items() if i+h<start and np.isfinite(a[:,col]).any()}
    schedule=[]
    for i in sorted({i for i,m in days}):
        if start<=i and i+h<end and (not schedule or i>schedule[-1]+h):schedule.append(i)
    return train,train_dates,schedule

def fit(a,h,width):
    x=a[:,:width];y=np.clip(a[:,21+HORIZONS.index(h)],-.5,.5)
    mu=x.mean(axis=0);sd=x.std(axis=0);sd=np.where(sd<1e-10,1.,sd)
    z=(x-mu)/sd
    w=np.linalg.solve(z.T@z+2*np.eye(width),z.T@(y-y.mean()))
    require(np.isfinite(w).all(),"FIT_FINITE")
    return mu,sd,w,float(y.mean())

def compare(days,cal,start,end,h):
    col=21+HORIZONS.index(h)
    train,train_dates,schedule=split(days,start,end,h)
    n=sum(map(len,train))
    base={"training_rows":n,"training_dates":len(train_dates),
        "last_training_exit":cal[max(train_dates)+h] if train_dates else None,
        "evaluation_dates":len(schedule),"signal_dates":[cal[i] for i in schedule]}
    eligible=sum(any((i,m) in days and np.isfinite(days[i,m][:,col]).sum()>=10 for m in MARKETS) for i in schedule)
    if n<1000 or len(train_dates)<60 or len(schedule)<5 or eligible<5:
        return {**base,"status":"SAMPLE_GATE_BLOCKED","model_fit_runs":0}
    a=np.concatenate(train);models={k:fit(a,h,width) for k,width in MODELS.items()}
    records={}
    for k,width in MODELS.items():
        mu,sd,w,intercept=models[k];windows=[]
        for i in schedule:
            for m in MARKETS:
                if (i,m) not in days:continue
                z=days[i,m];y=z[:,col];valid=np.isfinite(y)
                pred=((z[:,:width]-mu)/sd)@w+intercept
                require(np.isfinite(pred).all(),"PREDICTION_FINITE")
                # Select using predictions only, before checking outcome availability.
                selected=np.argsort(-pred,kind="stable")[:math.ceil(len(pred)*.2)]
                known=y[selected][valid[selected]]
                windows.append({"date":cal[i],"market":m,"rows":len(z),"missing_labels":int((~valid).sum()),
                    "selected":len(selected),"selected_known":len(known),"rank_ic":ic(pred[valid],y[valid]),
                    "complete_selected_mean_net":{str(c):float(np.mean(net(known,c))) if len(known)==len(selected) else None for c in COSTS}})
        records[k]=windows
    pairs=list(zip(records["base15"],records["market21"],strict=True))
    require(all((x["date"],x["market"],x["rows"])==(y["date"],y["market"],y["rows"]) for x,y in pairs),"MATCHED_EVAL")
    def delta(key):
        vals=[y-x for a,b in pairs if (x:=key(a)) is not None and (y:=key(b)) is not None]
        return {"paired_market_windows":len(vals),"mean":float(np.mean(vals)) if vals else None,"positive":sum(x>0 for x in vals)}
    def summarize(windows):
        v=[r["rank_ic"] for r in windows if r["rank_ic"] is not None]
        return {"mean_rank_ic":float(np.mean(v)) if v else None,"ic_market_windows":len(v),
            "selected":sum(r["selected"] for r in windows),"selected_known":sum(r["selected_known"] for r in windows),
            "windows":windows}
    return {**base,"status":"RETROSPECTIVE_COMPARISON_COMPLETE","model_fit_runs":2,
        "models":{k:summarize(v) for k,v in records.items()},
        "paired_rank_ic_delta":delta(lambda r:r["rank_ic"]),
        "paired_complete_selected_net_delta":{str(c):delta(lambda r:r["complete_selected_mean_net"][str(c)]) for c in COSTS}}

def run(root,supplement,key,dual_path,event_path):
    event=b.a.pinned(event_path,EVENT_SHA,4*1024*1024)
    require(event["status"]=="V111B_TPEX_EVENT_RESEARCH_COMPLETE" and event["catalog_sha256"]==b.CATALOG_SHA
        and event["tpex_event_count"]==69 and event["http_requests"]==0
        and event["model_release"]=="BLOCKED" and event["approved_training_rows"]==0,"V111B_GATE")
    cal=list(load_frozen_calendar(root,supplement))
    require(len(cal)==1216 and cal[0]=="2021-11-23" and cal[-1]=="2026-11-27","CALENDAR")
    dual=b.a.o.a.gate(dual_path)
    panel=Panel(cal,market_context(dual["rows"],cal))
    proof=join_run(root,cal,key,on_lag1=panel.receive)
    days,summary=panel.finish(proof)
    results=[]
    for year in ("2025","2026"):
        start=next(i for i,d in enumerate(cal) if d.startswith(year))
        end=max(i for i,d in enumerate(cal) if d.startswith(year))+1
        for h in HORIZONS:
            results.append({"year":year,"horizon":h,**compare(days,cal,start,end,h)})
    return {"status":"V111C_BASELINE_MARKET_RESEARCH_COMPLETE","baseline_feature_sha256":FEATURE_SHA,
        "matched_matrix_sha256":panel.matrix_sha.hexdigest(),"dual_market_sha256":b.a.o.a.PARENT_SHA,
        "event_replay_sha256":EVENT_SHA,"reference_sessions":len(cal),"baseline_rows":TOTAL,
        "matched_rows":sum(z["matched_rows"] for z in summary.values()),"markets":summary,
        "fields":list(FIELDS),"sector_features_used":False,"same_cohort_and_schedule":True,
        "within_market_date_cross_rank":True,"train_exit_strictly_before_eval":True,
        "evaluation_years_previously_examined":True,"true_prospective_holdout":False,
        "historical_availability_verified":False,"historical_roster_verified":False,"survivorship_bias_present":True,
        "raw_price_labels_only":True,"not_portfolio_performance":True,"model_selected":False,
        "results":results,**{k:0 for k in b.a.n.ZERO_FIELDS},
        "model_fit_runs":sum(r["model_fit_runs"] for r in results),"model_artifacts_persisted":0,
        "actual_predictions_issued":0,"trade_authorized":False,"model_release":"BLOCKED"}

def main():
    ap=argparse.ArgumentParser(description=__doc__)
    for k in ("root","calendar-supplement","vault","dual","events","output"):ap.add_argument("--"+k,type=Path,required=True)
    x=ap.parse_args()
    root=x.root.absolute();out=x.output.absolute()
    require(all(q.absolute().parent==root for q in (x.calendar_supplement,x.dual,x.events,out))
        and not any(p._is_reparse(q) or not q.is_dir() or (q/".git").exists() for q in (root,*root.parents))
        and out.suffix==".json" and not out.exists() and not out.is_symlink(),"PRIVATE_SCOPE")
    from scripts.twse_archive_key_vault import load_archive_key_hex
    key=load_archive_key_hex(x.vault)
    try:r=run(root,x.calendar_supplement.absolute(),key,x.dual.absolute(),x.events.absolute())
    finally:del key
    p.write_json(out,r)
    print(json.dumps({**r,"results":[{**z,"models":{k:{q:v for q,v in m.items() if q!="windows"} for k,m in z.get("models",{}).items()}} for z in r["results"]]},ensure_ascii=False,indent=2,allow_nan=False))
    print(out)

if __name__=="__main__":main()
