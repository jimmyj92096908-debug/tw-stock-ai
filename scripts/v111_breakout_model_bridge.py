"""V111F: fixed 20-session breakout/score/exit bridge, retrospective only."""
import argparse
from collections import Counter,defaultdict
from decimal import Decimal
import json
import math
from pathlib import Path
import numpy as np
from scripts import v111_model_reliability_audit as e
from scripts import v104_historical_swing_pilot as pilot
from scripts import v99_trailing_lifecycle_research as trail

d=e.d;c=e.c;p=e.p;require=e.require
AUDIT_SHA="a2bb31cf4f7ac6394f41044ca41ff3e45b2ca7db4dff6cd87f9340e0e730e748"
H=20;WARMUP=180;COST=25
ARMS=("hold20","structural_stop20","atr3_20")

class KeyPanel(c.Panel):
    def __init__(self,cal,market,dates):
        super().__init__(cal,market)
        self.dates=set(dates);self.keys=defaultdict(list)
    def receive(self,m,s,day,source,x,y):
        super().receive(m,s,day,source,x,y)
        if day in self.dates and (m,day) in self.market:
            self.keys[self.pos[day],m].append(s)

def screen(cal,i,lookup):
    history=cal[i-WARMUP+1:i+1]
    if len(history)!=WARMUP or any(day not in lookup for day in history):
        return "MISSING_HISTORY",None
    rows=[lookup[day] for day in history]
    if pilot.wave.analyze(rows)["status"]!="BREAKOUT_CANDIDATE":
        return "NO_FRESH_BREAKOUT",None
    z=pilot.entry.analyze(rows)
    if z["status"]!="BREAKOUT_WATCH" or z.get("trend")!="BULLISH_ALIGNMENT" or z["volume_evidence"]["status"]!="VOLUME_CONFIRMED_BREAKOUT_CANDIDATE":
        return "FILTER_REJECTED",None
    stop=Decimal(z["structural_stop"])
    cap=min(Decimal(z["reward_risk_entry_cap"]),Decimal(z["breakout_chase_cap"]))
    require(0<stop<cap,"ENTRY_GEOMETRY")
    return "BREAKOUT",{"history":rows,"stop":stop,"cap":cap}

def outcomes(cal,i,lookup,setup,label):
    def result(status,values=None):
        return {"status":status,"net":dict.fromkeys(ARMS) if values is None else values}
    days=cal[i+1:i+H+1]
    require(len(days)==H,"HORIZON")
    if days[0] not in lookup:return result("UNKNOWN_ENTRY")
    first=Decimal(lookup[days[0]]["open"])
    if not setup["stop"]<first<=setup["cap"]:
        # Explicit no-entry cash outcome, not a hypothetical executed trade.
        return result("OPEN_REJECTED",{a:0. for a in ARMS})
    if any(day not in lookup or lookup[day]["volume"]<=0 for day in days) or not math.isfinite(label):
        return result("UNKNOWN_PATH")
    rows=[lookup[day] for day in days]
    gross=float(Decimal(rows[-1]["close"])/first-1)
    require(abs(gross-label)<=1e-10,"RAW_LABEL_PARITY")
    net={"hold20":float(c.net(gross,COST))}
    for arm,policy in (("structural_stop20","fixed_stop"),("atr3_20","atr3")):
        z=trail.simulate(cal,setup["history"]+rows,signal_date=cal[i],end_date=days[-1],
            initial_stop=setup["stop"],entry_cap=setup["cap"],policy=policy)
        require(z["status"] in ("EXITED_SCENARIO","OPEN_CENSORED"),"EXIT_SCENARIO")
        raw=Decimal(z["exit_price"] if z["status"]=="EXITED_SCENARIO" else z["last_observed_close"])
        net[arm]=float(c.net(float(raw/first-1),COST))
    return result("ASSUMED_ENTRY_COMPLETE",net)

def collect(root,cal,key,requests):
    # Only the preregistered evaluation signal keys are considered.
    wanted=defaultdict(dict)
    for (i,m),items in requests.items():
        for sid,score,label in items:
            require(i not in wanted[m,sid],"DUPLICATE_REQUEST")
            wanted[m,sid][i]=(score,label)
    found={};counts=Counter();active=None;lookup={}
    def finish():
        if active not in wanted:return
        for i,(score,label) in sorted(wanted[active].items()):
            m,s=active
            status,setup=screen(cal,i,lookup)
            counts[status]+=1
            z={"stock_id":s,"score":score,"screen":status}
            if setup is not None:z.update(outcomes(cal,i,lookup,setup,label))
            found[i,m,s]=z
    def receive(row):
        nonlocal active,lookup
        ident=tuple(row[:2])
        if ident!=active:
            finish();active=ident;lookup={}
        if ident in wanted:
            require(row[2] not in lookup,"DUPLICATE_BAR")
            lookup[row[2]]=pilot.bar(row)
    footer=pilot.verify(root/pilot.NAME,key,cal,pilot.BASELINE,on_row=receive)
    require(footer["rows_sha256"]==pilot.SNAPSHOT_HASH,"PRICE_PIN")
    finish()
    require(len(found)==sum(map(len,requests.values()))==sum(counts.values()),"SCREEN_CONSERVATION")
    return found,dict(counts)

def summarize(rows):
    counts=Counter(r["status"] for r in rows)
    complete=all(all(r["net"][a] is not None for a in ARMS) for r in rows)
    # Empty screen is a recorded no-signal window; not a return observation.
    return {"signals":len(rows),"status_counts":dict(counts),
        "complete_signal_outcomes":bool(rows) and complete,
        "mean_net_per_signal":{a:float(np.mean([r["net"][a] for r in rows]))
            if rows and complete else None for a in ARMS}}

def window_report(items,found,i,m):
    rows=[found[i,m,s] for s,_,_ in items]
    candidates=[r for r in rows if r["screen"]=="BREAKOUT"]
    # Selection uses score only; open rejection and missing future paths do not replace a pick.
    ranked=sorted(candidates,key=lambda r:(-r["score"],r["stock_id"]))[:math.ceil(len(candidates)*.2)]
    return {"market":m,"feature_rows":len(rows),"screen_counts":dict(Counter(r["screen"] for r in rows)),
        "all_breakouts":summarize(candidates),"ranked_breakouts":summarize(ranked)}

def aggregate(windows):
    out={}
    for cohort in ("all_breakouts","ranked_breakouts"):
        rows=[w[cohort] for w in windows];counts=Counter()
        for r in rows:counts.update(r["status_counts"])
        valid=[w for w in windows if w[cohort]["complete_signal_outcomes"]]
        grouped=defaultdict(list)
        for w in valid:grouped[w["date"]].append(w[cohort]["mean_net_per_signal"])
        daily=[{a:float(np.mean([z[a] for z in v])) for a in ARMS} for v in grouped.values()]
        out[cohort]={"signals":sum(r["signals"] for r in rows),"status_counts":dict(counts),
            "nonempty_windows":sum(r["signals"]>0 for r in rows),"complete_windows":len(valid),
            "complete_dates":len(daily),
            "absolute":{a:e.daily_summary([z[a] for z in daily]) for a in ARMS},
            "delta_vs_hold20":{a:e.daily_summary([z[a]-z["hold20"] for z in daily]) for a in ARMS[1:]}}
    return out

def run(root,supplement,key,dual_path,baseline_path,audit_path):
    baseline=c.b.a.pinned(baseline_path,d.PARENT_SHA,16*1024*1024)
    audit=c.b.a.pinned(audit_path,AUDIT_SHA,16*1024*1024)
    require(baseline["status"]=="V111C_BASELINE_MARKET_RESEARCH_COMPLETE"
        and baseline["matched_rows"]==c.TOTAL and baseline["matched_matrix_sha256"]==d.MATRIX_SHA
        and audit["status"]=="V111E_MODEL_RELIABILITY_AUDIT_COMPLETE"
        and audit["baseline_sha256"]==d.PARENT_SHA and audit["regime_sha256"]==e.REGIME_SHA
        and audit["matched_matrix_sha256"]==d.MATRIX_SHA and audit["market_windows"]==188
        and all(z["model_release"]=="BLOCKED" and z["model_selected"] is False
        and z["trade_authorized"] is False and z["approved_training_rows"]==0 for z in (baseline,audit)),"PARENT_GATE")
    folds=[z for z in baseline["results"] if z["horizon"]==H]
    require([z["year"] for z in folds]==["2025","2026"],"FOLD_ROSTER")
    cal=list(c.load_frozen_calendar(root,supplement))
    require(len(cal)==1216 and cal[0]=="2021-11-23" and cal[-1]=="2026-11-27","CALENDAR")
    dual=c.b.a.o.a.gate(dual_path)
    panel=KeyPanel(cal,c.market_context(dual["rows"],cal),[day for z in folds for day in z["signal_dates"]])
    proof=c.join_run(root,cal,key,on_lag1=panel.receive)
    days,summary=panel.finish(proof)
    require(panel.matrix_sha.hexdigest()==d.MATRIX_SHA and summary==baseline["markets"],"MATRIX_PARITY")
    requests={};fold_windows={}
    for old in folds:
        indices=[i for i,day in enumerate(cal) if day.startswith(old["year"])]
        train,dates,schedule=c.split(days,indices[0],indices[-1]+1,H)
        require(sum(map(len,train))==old["training_rows"] and len(dates)==old["training_dates"]
            and cal[max(dates)+H]==old["last_training_exit"]
            and [cal[i] for i in schedule]==old["signal_dates"],"SPLIT_PARITY")
        model=c.fit(np.concatenate(train),H,15)
        replay=[];ks=[]
        for i in schedule:
            for m in c.MARKETS:
                if (i,m) not in days:continue
                a=days[i,m];ids=panel.keys[i,m]
                require(len(ids)==len(a) and ids==sorted(set(ids)) and not set(ids)&{"1589","1808"},"STOCK_KEYS")
                pred=d.predict(a,model)
                z,_=d.evaluate(a,pred,H)
                replay.append({"date":cal[i],"market":m,**z})
                requests[i,m]=[(s,float(x),float(y)) for s,x,y in zip(ids,pred,a[:,22],strict=True)]
                ks.append((i,m))
        d.baseline_parity(replay,old["models"]["base15"]["windows"])
        fold_windows[old["year"]]=ks
    require(len(requests)==42,"BASE_WINDOWS")
    print("V111F BASELINE REPLAY PASS; SCANNING BREAKOUTS",flush=True)
    found,counts=collect(root,cal,key,requests)
    results=[]
    for year,ks in fold_windows.items():
        windows=[{"date":cal[i],**window_report(requests[i,m],found,i,m)} for i,m in ks]
        results.append({"year":year,"horizon":H,"windows":windows,**aggregate(windows)})
    return {"status":"V111F_BREAKOUT_MODEL_BRIDGE_RESEARCH_COMPLETE","baseline_sha256":d.PARENT_SHA,
        "audit_sha256":AUDIT_SHA,"matched_matrix_sha256":d.MATRIX_SHA,"research_rows":c.TOTAL,
        "baseline_windows_replayed":len(requests),"screened_feature_rows":len(found),"screen_counts":counts,
        "horizon":H,"warmup":WARMUP,"slippage_bps":COST,"arms":list(ARMS),"results":results,
        "entry_policy":"V97 fresh breakout, bullish alignment, volume confirmed, next open within structural cap",
        "ranked_policy":"top 20 percent of breakout candidates by Base15 score before outcome",
        "zero_only_for_known_open_rejection":True,"missing_outcomes_imputed":False,
        "no_signal_windows_not_return_observations":True,"scheduled_close_for_surviving_positions":True,
        "fillability_assumed_not_verified":True,"historical_availability_verified":False,
        "historical_roster_verified":False,"corporate_actions_verified":False,"raw_price_labels_only":True,
        "survivorship_bias_present":True,"true_prospective_holdout":False,"not_portfolio_performance":True,
        "model_selected":False,**{k:0 for k in c.b.a.n.ZERO_FIELDS},"model_fit_runs":2,
        "model_artifacts_persisted":0,"actual_predictions_issued":0,"trade_authorized":False,"model_release":"BLOCKED"}

def main():
    ap=argparse.ArgumentParser(description=__doc__)
    for k in ("root","calendar-supplement","vault","dual","baseline","audit","output"):ap.add_argument("--"+k,type=Path,required=True)
    x=ap.parse_args();root=x.root.absolute();out=x.output.absolute()
    require(all(q.absolute().parent==root for q in (x.calendar_supplement,x.dual,x.baseline,x.audit,out))
        and not any(p._is_reparse(q) or not q.is_dir() or (q/".git").exists() for q in (root,*root.parents))
        and out.suffix==".json" and not out.exists() and not out.is_symlink(),"PRIVATE_SCOPE")
    from scripts.twse_archive_key_vault import load_archive_key_hex
    key=load_archive_key_hex(x.vault)
    try:r=run(root,x.calendar_supplement.absolute(),key,x.dual.absolute(),x.baseline.absolute(),x.audit.absolute())
    finally:del key
    p.write_json(out,r)
    print(json.dumps({**r,"results":[{k:v for k,v in z.items() if k!="windows"} for z in r["results"]]},
        ensure_ascii=False,indent=2,allow_nan=False))
    print(out)
if __name__=="__main__":main()
