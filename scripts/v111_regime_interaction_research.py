"""V111D: fixed regime interactions against pinned V111C baseline; research only."""
import argparse
from collections import Counter, defaultdict
import json
import math
from pathlib import Path
import numpy as np
from scripts import v111_baseline_market_research as c

p=c.p
require=c.require
PARENT_SHA="f334ce32c447fd4c754c01b92a7a538e80eabfcc5d104451bed3b77280939832"
MATRIX_SHA="a992c573e7644aa28537ec9a7487956bb40a0341a394d675e6dd0366aa21cd1f"
FIELDS=c.FIELDS+tuple("regime_x_"+s for s in c.NAMES)
EPS=1e-10

def design(a):
    require(a.ndim==2 and a.shape[1]==23 and len(a)>0 and np.isfinite(a[:,:21]).all(),"DESIGN_SCOPE")
    # All three flags are observed at the signal close, not at the exit.
    flags=a[:,[16,18,20]]
    require(np.isin(flags,[0.,1.]).all(),"REGIME_FLAGS")
    regime=2*flags.mean(axis=1)-1
    return np.column_stack((a[:,:21],a[:,:15]*regime[:,None]))

def group_regime(a):
    require(len(a)>0 and np.all(a[:,15:21]==a[0,15:21]),"MARKET_DATE_CONTEXT")
    flags=a[0,[16,18,20]]
    require(np.isin(flags,[0.,1.]).all(),"REGIME_FLAGS")
    k=int(flags.sum())
    return "STRONG" if k==3 else "WEAK" if k==0 else "MIXED"

def fit_regime(train,h):
    # Accumulate sufficient statistics per market/date block: no full
    # million-row interaction matrix, no test-derived scaling.
    width=36;col=21+c.HORIZONS.index(h)
    n=0;s=np.zeros(width);q=np.zeros((width,width))
    xy=np.zeros(width);sy=0.;regimes=Counter()
    for a in train:
        require(np.isfinite(a[:,col]).all(),"TRAIN_LABEL")
        regimes[group_regime(a)]+=len(a)
        x=design(a);y=np.clip(a[:,col],-.5,.5)
        n+=len(a);s+=x.sum(axis=0);q+=x.T@x;xy+=x.T@y;sy+=float(y.sum())
    require(n>0 and len(regimes)>=2,"INSUFFICIENT_REGIMES")
    mu=s/n;b=sy/n
    gram=q-n*np.outer(mu,mu)
    var=np.diag(gram)/n
    require(np.all(var>=-EPS),"VARIANCE")
    sd=np.sqrt(np.maximum(var,0.));sd=np.where(sd<1e-10,1.,sd)
    w=np.linalg.solve(gram/np.outer(sd,sd)+2*np.eye(width),(xy-s*b)/sd)
    require(np.isfinite(w).all(),"FIT_FINITE")
    return (mu,sd,w,b),dict(regimes)

def predict(a,model,interaction=False):
    mu,sd,w,b=model
    x=design(a) if interaction else a[:,:15]
    z=(x-mu)/sd@w+b
    require(np.isfinite(z).all(),"PREDICTION_FINITE")
    return z

def evaluate(a,pred,h):
    y=a[:,21+c.HORIZONS.index(h)]
    valid=np.isfinite(y)
    selected=np.argsort(-pred,kind="stable")[:math.ceil(len(pred)*.2)]
    known=y[selected][valid[selected]]
    return {"rows":len(a),"missing_labels":int((~valid).sum()),"selected":len(selected),
        "selected_known":len(known),"rank_ic":c.ic(pred[valid],y[valid]),
        "complete_selected_mean_net":{str(k):float(np.mean(c.net(known,k)))
            if len(known)==len(selected) else None for k in c.COSTS}},selected

def near(a,b):
    if a is None or b is None:return a is b
    return math.isfinite(a) and math.isfinite(b) and abs(a-b)<=EPS

def baseline_parity(actual,expected):
    require(len(actual)==len(expected),"BASE_WINDOW_COUNT")
    for a,b in zip(actual,expected,strict=True):
        require(all(a[k]==b[k] for k in ("date","market","rows","missing_labels","selected","selected_known"))
            and near(a["rank_ic"],b["rank_ic"]) and all(near(a["complete_selected_mean_net"][str(k)],
            b["complete_selected_mean_net"][str(k)]) for k in c.COSTS),"BASE_WINDOW_PARITY")

def stats(values):
    return {"count":len(values),"mean":float(np.mean(values)) if values else None,
        "positive":sum(x>EPS for x in values),"negative":sum(x<-EPS for x in values),
        "approximately_zero":sum(abs(x)<=EPS for x in values)}

def paired(rows,key):
    by_date=defaultdict(list);by_regime=defaultdict(list);all_values=[]
    for r in rows:
        a,b=key(r["base15"]),key(r["regime36"])
        if a is None or b is None:continue
        v=b-a
        all_values.append(v);by_date[r["date"]].append(v);by_regime[r["regime"]].append(v)
    # Equal weight per distinct date, not treating two correlated markets as two independent dates.
    return {"market_windows":stats(all_values),
        "equal_date_weight":stats([float(np.mean(v)) for v in by_date.values()]),
        "by_regime":{k:stats(v) for k,v in sorted(by_regime.items())}}

def compare(days,cal,start,end,h,prior):
    train,dates,schedule=c.split(days,start,end,h)
    n=sum(map(len,train))
    require(prior["status"]=="RETROSPECTIVE_COMPARISON_COMPLETE"
        and prior["training_rows"]==n and prior["training_dates"]==len(dates)
        and prior["last_training_exit"]==cal[max(dates)+h]
        and prior["signal_dates"]==[cal[i] for i in schedule]
        and prior["evaluation_dates"]==len(schedule),"SPLIT_PARITY")
    require(n>=1000 and len(dates)>=60 and len(schedule)>=5,"SAMPLE_GATE")
    base=c.fit(np.concatenate(train),h,15)
    alternative,regimes=fit_regime(train,h)
    rows=[];baseline=[]
    for i in schedule:
        for market in c.MARKETS:
            if (i,market) not in days:continue
            a=days[i,market];g=group_regime(a)
            x,ix=evaluate(a,predict(a,base),h)
            y,iy=evaluate(a,predict(a,alternative,True),h)
            baseline.append({"date":cal[i],"market":market,**x})
            rows.append({"date":cal[i],"market":market,"regime":g,"base15":x,"regime36":y,
                "selection_overlap":len(set(ix)&set(iy))/len(ix)})
    baseline_parity(baseline,prior["models"]["base15"]["windows"])
    return {"year":prior["year"],"horizon":h,"training_rows":n,"training_dates":len(dates),
        "last_training_exit":prior["last_training_exit"],"evaluation_dates":len(schedule),
        "training_regime_rows":regimes,"model_fit_runs":2,"baseline_window_replay_verified":True,
        "base15_mean_rank_ic":prior["models"]["base15"]["mean_rank_ic"],
        "market21_prior_mean_rank_ic":prior["models"]["market21"]["mean_rank_ic"],
        "regime36_mean_rank_ic":stats([r["regime36"]["rank_ic"] for r in rows
            if r["regime36"]["rank_ic"] is not None])["mean"],
        "mean_selection_overlap":float(np.mean([r["selection_overlap"] for r in rows])),
        "paired_rank_ic_delta":paired(rows,lambda r:r["rank_ic"]),
        "paired_complete_selected_net_delta":{str(k):paired(rows,lambda r:r["complete_selected_mean_net"][str(k)])
            for k in c.COSTS},"windows":rows}

def run(root,supplement,key,dual_path,parent_path):
    parent=c.b.a.pinned(parent_path,PARENT_SHA,16*1024*1024)
    require(parent["status"]=="V111C_BASELINE_MARKET_RESEARCH_COMPLETE"
        and parent["baseline_rows"]==parent["matched_rows"]==c.TOTAL
        and parent["baseline_feature_sha256"]==c.FEATURE_SHA and parent["matched_matrix_sha256"]==MATRIX_SHA
        and parent["dual_market_sha256"]==c.b.a.o.a.PARENT_SHA
        and parent["event_replay_sha256"]==c.EVENT_SHA and parent["fields"]==list(c.FIELDS)
        and parent["model_fit_runs"]==8 and parent["model_release"]=="BLOCKED"
        and parent["model_selected"] is False and parent["true_prospective_holdout"] is False
        and parent["trade_authorized"] is False
        and all(type(parent[k]) is int and parent[k]==0 for k in c.b.a.n.ZERO_FIELDS if k!="model_fit_runs"),
        "PARENT_GATE")
    cal=list(c.load_frozen_calendar(root,supplement))
    require(len(cal)==1216 and cal==sorted(set(cal)) and cal[0]=="2021-11-23" and cal[-1]=="2026-11-27","CALENDAR")
    dual=c.b.a.o.a.gate(dual_path)
    panel=c.Panel(cal,c.market_context(dual["rows"],cal))
    proof=c.join_run(root,cal,key,on_lag1=panel.receive)
    days,summary=panel.finish(proof)
    require(panel.matrix_sha.hexdigest()==MATRIX_SHA and summary==parent["markets"],"MATRIX_PARITY")
    require([(r["year"],r["horizon"]) for r in parent["results"]]==
        [(y,h) for y in ("2025","2026") for h in c.HORIZONS],"FOLD_ROSTER")
    results=[]
    for r in parent["results"]:
        print("V111D FOLD",r["year"],r["horizon"],flush=True)
        indices=[i for i,d in enumerate(cal) if d.startswith(r["year"])]
        results.append(compare(days,cal,indices[0],indices[-1]+1,r["horizon"],r))
    return {"status":"V111D_REGIME_INTERACTION_RESEARCH_COMPLETE","parent_sha256":PARENT_SHA,
        "matched_matrix_sha256":MATRIX_SHA,"matched_rows":c.TOTAL,"reference_sessions":len(cal),
        "fields":list(FIELDS),"regime_formula":"2 * mean(above_ma20,above_ma60,above_ma120) - 1",
        "ridge_lambda":2,"same_cohort_and_schedule":True,"train_exit_strictly_before_eval":True,
        "baseline_windows_replayed":sum(len(r["windows"]) for r in results),
        "historical_availability_verified":False,"historical_roster_verified":False,
        "survivorship_bias_present":True,"raw_price_labels_only":True,"not_portfolio_performance":True,
        "true_prospective_holdout":False,"evaluation_years_previously_examined":True,
        "model_selected":False,"results":results,**{k:0 for k in c.b.a.n.ZERO_FIELDS},
        "model_fit_runs":sum(r["model_fit_runs"] for r in results),"new_interaction_fits":len(results),
        "model_artifacts_persisted":0,"actual_predictions_issued":0,"trade_authorized":False,"model_release":"BLOCKED"}

def main():
    ap=argparse.ArgumentParser(description=__doc__)
    for k in ("root","calendar-supplement","vault","dual","parent","output"):ap.add_argument("--"+k,type=Path,required=True)
    x=ap.parse_args();root=x.root.absolute();out=x.output.absolute()
    require(all(q.absolute().parent==root for q in (x.calendar_supplement,x.dual,x.parent,out))
        and not any(p._is_reparse(q) or not q.is_dir() or (q/".git").exists() for q in (root,*root.parents))
        and out.suffix==".json" and not out.exists() and not out.is_symlink(),"PRIVATE_SCOPE")
    from scripts.twse_archive_key_vault import load_archive_key_hex
    key=load_archive_key_hex(x.vault)
    try:r=run(root,x.calendar_supplement.absolute(),key,x.dual.absolute(),x.parent.absolute())
    finally:del key
    p.write_json(out,r)
    print(json.dumps({**r,"results":[{**z,"windows":len(z["windows"])} for z in r["results"]]},
        ensure_ascii=False,indent=2,allow_nan=False))
    print(out)
if __name__=="__main__":main()
