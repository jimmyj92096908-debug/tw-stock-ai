"""V111G: daily breakout coverage with unchanged V111F rules and sparse-window replay."""
import argparse
from bisect import bisect_left,bisect_right
from collections import Counter,defaultdict
import json
import math
from pathlib import Path
import numpy as np
from scripts import v111_breakout_model_bridge as f

c=f.c;d=f.d;e=f.e;p=f.p;require=f.require
PARENT_SHA="b6b107dacdc63245ede4fcbc2c48f581d6e8151c0b41c0094c45300aa47f420e"
H=f.H;W=f.WARMUP

class FastWave:
    """Exact integer-price necessary/sufficient check for V95 breakout status.

    Strict pivots with 3 bars on either side, recompressed separately inside
    each 180-session prefix. No future bar is needed for an included pivot.
    Only complete history windows are classified.
    """
    def __init__(self,prices):
        self.a=np.asarray(prices,dtype=np.int64)
        require(self.a.ndim==2 and self.a.shape[1]==4,"PRICE_SHAPE")
        o,h,l,z=self.a.T
        present=o>0
        require(np.all(self.a[~present]==0) and np.all(l[present]>0)
            and np.all(l[present]<=np.minimum(o[present],z[present]))
            and np.all(np.maximum(o[present],z[present])<=h[present]),"PRICE_SCOPE")
        self.missing=np.concatenate(([0],np.cumsum(~present)))
        self.piv=[]
        self.positions=[]
        for j in range(3,len(o)-3):
            if self.missing[j+4]!=self.missing[j-3]:continue
            neighbors=(j-3,j-2,j-1,j+1,j+2,j+3)
            hi=all(h[j]>h[k] for k in neighbors)
            lo=all(l[j]<l[k] for k in neighbors)
            if hi==lo:continue
            self.positions.append(j)
            self.piv.append((j,"high" if hi else "low",int(h[j] if hi else l[j])))
    def status(self,i):
        start=i-W+1
        require(0<=i<len(self.a),"SIGNAL_INDEX")
        if start<0 or self.missing[i+1]!=self.missing[start]:return "MISSING_HISTORY"
        ps=[]
        left=bisect_left(self.positions,start+3)
        right=bisect_right(self.positions,i-3)
        for x in self.piv[left:right]:
            if ps and ps[-1][1]==x[1]:
                if (x[1]=="high" and x[2]>ps[-1][2]) or (x[1]=="low" and x[2]<ps[-1][2]):
                    ps[-1]=x
            else:ps.append(x)
        if len(ps)<3:return "NO_FRESH_BREAKOUT"
        l,h,q=ps[-3:]
        if (l[1],h[1],q[1])!=("low","high","low") or not l[2]<q[2]<h[2]:
            return "NO_FRESH_BREAKOUT"
        if np.any(self.a[q[0]+1:i+1,2]<q[2]) or np.any(self.a[h[0]+1:i,3]>h[2]) or self.a[i,3]<=h[2]:
            return "NO_FRESH_BREAKOUT"
        return "FRESH"

def collect(root,cal,key,requests,sparse,*,on_candidate=None):
    wanted=defaultdict(dict)
    for (i,m),items in requests.items():
        for sid,score,label in items:
            require(i not in wanted[m,sid],"DUPLICATE_REQUEST")
            wanted[m,sid][i]=(score,label)
    counts=defaultdict(Counter);candidates=defaultdict(list)
    active=None;lookup={};prices=None;pos={day:i for i,day in enumerate(cal)}
    checked=0;series=0
    def finish():
        nonlocal checked,series
        if active not in wanted:return
        fast=FastWave(prices)
        m,s=active
        for i,(score,label) in sorted(wanted[active].items()):
            status=fast.status(i);setup=None
            if (i,m) in sparse or status=="FRESH":
                actual,setup=f.screen(cal,i,lookup)
                expected="FRESH" if actual in ("BREAKOUT","FILTER_REJECTED") else actual
                require(status==expected,"FAST_WAVE_PARITY")
                status=actual;checked+=1
            counts[i,m][status]+=1
            if setup is not None:
                record={"stock_id":s,"score":score,"screen":"BREAKOUT",
                    **f.outcomes(cal,i,lookup,setup,label)}
                candidates[i,m].append(record)
                if on_candidate is not None:
                    on_candidate(cal,i,m,s,lookup,setup,record)
        series+=1
        if series%100==0:print("V111G SCANNED STOCK SERIES",series,"/",len(wanted),flush=True)
    def receive(row):
        nonlocal active,lookup,prices
        ident=tuple(row[:2])
        if ident!=active:
            finish();active=ident;lookup={}
            prices=np.zeros((len(cal),4),dtype=np.int64) if ident in wanted else None
        if ident in wanted:
            require(row[2] not in lookup,"DUPLICATE_BAR")
            lookup[row[2]]=f.pilot.bar(row)
            prices[pos[row[2]]]=list(map(int,row[3].split(",")[:4]))
    footer=f.pilot.verify(root/f.pilot.NAME,key,cal,f.pilot.BASELINE,on_row=receive)
    require(footer["rows_sha256"]==f.pilot.SNAPSHOT_HASH,"PRICE_PIN")
    finish()
    require(series==len(wanted) and all(sum(counts[k].values())==len(items)
        and counts[k]["BREAKOUT"]==len(candidates[k]) for k,items in requests.items()),"SCREEN_CONSERVATION")
    return counts,candidates,checked

def window(i,m,cal,counts,candidates):
    n=len(candidates)
    ranked=sorted(candidates,key=lambda r:(-r["score"],r["stock_id"]))[:math.ceil(n*.2)]
    require(counts.get("BREAKOUT",0)==n,"CANDIDATE_COUNTS")
    return {"date":cal[i],"market":m,"feature_rows":sum(counts.values()),
        "screen_counts":dict(counts),"all_breakouts":f.summarize(candidates),
        "ranked_breakouts":f.summarize(ranked)}

def incremental(windows):
    eligible=[w for w in windows if w["all_breakouts"]["signals"]>w["ranked_breakouts"]["signals"]]
    complete=[w for w in eligible if w["all_breakouts"]["complete_signal_outcomes"]
        and w["ranked_breakouts"]["complete_signal_outcomes"]]
    grouped=defaultdict(list)
    for w in complete:grouped[w["date"]].append(w)
    deltas={}
    for arm in f.ARMS:
        values=[float(np.mean([w["ranked_breakouts"]["mean_net_per_signal"][arm]-
            w["all_breakouts"]["mean_net_per_signal"][arm] for w in rows])) for rows in grouped.values()]
        deltas[arm]=e.daily_summary(values)
    return {"ranking_changes_selection_windows":len(eligible),"ranking_changes_selection_dates":len({w["date"] for w in eligible}),
        "common_complete_windows":len(complete),"common_complete_dates":len(grouped),
        "ranked_minus_all":deltas,"all_includes_ranked":True,"overlapping_horizons":True}

def run(root,supplement,key,dual_path,baseline_path,parent_path,*,on_candidate=None):
    baseline=c.b.a.pinned(baseline_path,d.PARENT_SHA,16*1024*1024)
    parent=c.b.a.pinned(parent_path,PARENT_SHA,16*1024*1024)
    require(baseline["status"]=="V111C_BASELINE_MARKET_RESEARCH_COMPLETE"
        and baseline["matched_rows"]==c.TOTAL and baseline["matched_matrix_sha256"]==d.MATRIX_SHA
        and parent["status"]=="V111F_BREAKOUT_MODEL_BRIDGE_RESEARCH_COMPLETE"
        and parent["baseline_sha256"]==d.PARENT_SHA and parent["audit_sha256"]==f.AUDIT_SHA
        and parent["matched_matrix_sha256"]==d.MATRIX_SHA and parent["research_rows"]==c.TOTAL
        and parent["baseline_windows_replayed"]==42 and parent["screened_feature_rows"]==27398
        and parent["screen_counts"]=={"NO_FRESH_BREAKOUT":27195,"FILTER_REJECTED":200,"BREAKOUT":3}
        and parent["arms"]==list(f.ARMS) and parent["horizon"]==H and parent["warmup"]==W
        and parent["slippage_bps"]==f.COST and parent["model_fit_runs"]==2
        and all(z["model_release"]=="BLOCKED" and z["model_selected"] is False
        and z["trade_authorized"] is False and z["approved_training_rows"]==0 for z in (baseline,parent)),"PARENT_GATE")
    cal=list(c.load_frozen_calendar(root,supplement))
    require(len(cal)==1216 and cal==sorted(set(cal)) and cal[0]=="2021-11-23" and cal[-1]=="2026-11-27","CALENDAR")
    dual=c.b.a.o.a.gate(dual_path)
    panel=f.KeyPanel(cal,c.market_context(dual["rows"],cal),[day for day in cal if day[:4] in ("2025","2026")])
    proof=c.join_run(root,cal,key,on_lag1=panel.receive)
    days,summary=panel.finish(proof)
    require(panel.matrix_sha.hexdigest()==d.MATRIX_SHA and summary==baseline["markets"],"MATRIX_PARITY")
    folds=[z for z in baseline["results"] if z["horizon"]==H]
    require([z["year"] for z in folds]==[z["year"] for z in parent["results"]]==["2025","2026"],"FOLD_ROSTER")
    requests={};sparse=set();folds_keys={}
    for old in folds:
        indices=[i for i,day in enumerate(cal) if day.startswith(old["year"])]
        start,end=indices[0],indices[-1]+1
        train,dates,schedule=c.split(days,start,end,H)
        require(sum(map(len,train))==old["training_rows"] and len(dates)==old["training_dates"]
            and cal[max(dates)+H]==old["last_training_exit"]
            and [cal[i] for i in schedule]==old["signal_dates"],"SPLIT_PARITY")
        model=c.fit(np.concatenate(train),H,15)
        replay=[];ks=[]
        for i in range(start,end-H):
            for m in c.MARKETS:
                if (i,m) not in days:continue
                a=days[i,m];ids=panel.keys[i,m]
                require(len(ids)==len(a) and ids==sorted(set(ids)) and not set(ids)&{"1589","1808"},"STOCK_KEYS")
                pred=d.predict(a,model)
                if i in schedule:
                    z,_=d.evaluate(a,pred,H)
                    replay.append({"date":cal[i],"market":m,**z});sparse.add((i,m))
                requests[i,m]=[(s,float(x),float(y)) for s,x,y in zip(ids,pred,a[:,22],strict=True)]
                ks.append((i,m))
        d.baseline_parity(replay,old["models"]["base15"]["windows"])
        folds_keys[old["year"]]=ks
    require(len(sparse)==42 and sum(len(requests[k]) for k in sparse)==27398,"BASE_WINDOWS")
    print("V111G BASELINE REPLAY PASS; DAILY WINDOWS",len(requests),"ROWS",sum(map(len,requests.values())),flush=True)
    counts,candidates,checked=collect(root,cal,key,requests,sparse,on_candidate=on_candidate)
    results=[]
    for old in parent["results"]:
        year=old["year"];ks=folds_keys[year]
        windows=[window(i,m,cal,counts[i,m],candidates[i,m]) for i,m in ks]
        replay=[w for k,w in zip(ks,windows,strict=True) if k in sparse]
        require(replay==old["windows"],"V111F_WINDOW_REPLAY")
        results.append({"year":year,"horizon":H,"market_windows":len(windows),"windows":windows,
            **f.aggregate(windows),"ai_incremental_comparison":incremental(windows)})
    total=Counter()
    for z in counts.values():total.update(z)
    return {"status":"V111G_DAILY_BREAKOUT_COVERAGE_RESEARCH_COMPLETE","parent_sha256":PARENT_SHA,
        "baseline_sha256":d.PARENT_SHA,"matched_matrix_sha256":d.MATRIX_SHA,"research_rows":c.TOTAL,
        "sparse_windows_replayed":42,"sparse_rows_replayed":27398,"daily_market_windows":len(requests),
        "screened_feature_rows":sum(total.values()),"screen_counts":dict(total),"full_wave_checks":checked,
        "horizon":H,"warmup":W,"slippage_bps":f.COST,"arms":list(f.ARMS),"results":results,
        "same_entry_and_exit_rules":True,"overlapping_horizons":True,"independent_samples_claimed":False,
        "zero_only_for_known_open_rejection":True,"missing_outcomes_imputed":False,"no_signal_windows_not_return_observations":True,
        "fillability_assumed_not_verified":True,"historical_availability_verified":False,"historical_roster_verified":False,
        "corporate_actions_verified":False,"raw_price_labels_only":True,"survivorship_bias_present":True,
        "true_prospective_holdout":False,"not_portfolio_performance":True,"model_selected":False,
        **{k:0 for k in c.b.a.n.ZERO_FIELDS},"model_fit_runs":2,"model_artifacts_persisted":0,
        "actual_predictions_issued":0,"trade_authorized":False,"model_release":"BLOCKED"}

def main():
    ap=argparse.ArgumentParser(description=__doc__)
    for k in ("root","calendar-supplement","vault","dual","baseline","parent","output"):ap.add_argument("--"+k,type=Path,required=True)
    x=ap.parse_args();root=x.root.absolute();out=x.output.absolute()
    require(all(q.absolute().parent==root for q in (x.calendar_supplement,x.dual,x.baseline,x.parent,out))
        and not any(p._is_reparse(q) or not q.is_dir() or (q/".git").exists() for q in (root,*root.parents))
        and out.suffix==".json" and not out.exists() and not out.is_symlink(),"PRIVATE_SCOPE")
    from scripts.twse_archive_key_vault import load_archive_key_hex
    key=load_archive_key_hex(x.vault)
    try:r=run(root,x.calendar_supplement.absolute(),key,x.dual.absolute(),x.baseline.absolute(),x.parent.absolute())
    finally:del key
    p.write_json(out,r)
    print(json.dumps({**r,"results":[{k:v for k,v in z.items() if k!="windows"} for z in r["results"]]},
        ensure_ascii=False,indent=2,allow_nan=False))
    print(out)
if __name__=="__main__":main()
