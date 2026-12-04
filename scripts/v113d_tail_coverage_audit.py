"""V113D: audit the recent feature tail before incremental source retrieval.

Replay existing authenticated archives only. Identify the exact per-market,
per-session price, technical and lagged institutional dependencies. No label
filter, new data acquisition, inference, training or production writes.
"""
import argparse
from collections import Counter,defaultdict
import hashlib
import json
from pathlib import Path
import numpy as np
from scripts import v113c_frozen_inference_research as v

c=v.c;a=v.a;p=v.p;require=v.require
PARENT_SHA="cf2abdcf60a3ea723945c6d8cd7e980e40e0c56957eafd2202a9fe91f5bd6648"
TAIL=30
MARKETS=tuple(c.MARKETS)

def dependencies(cal,i,available):
    require(type(i) is int and 20<=i<len(cal),"WINDOW_INDEX")
    return [day for day in cal[i-20:i] if day not in available]

def diagnose(cal,tech,joined,bars,chips,available,*,tail=TAIL):
    require(cal==sorted(set(cal)) and type(tail) is int and 1<=tail<=len(cal)-20
        and set(available)==set(MARKETS),"TAIL_SCOPE")
    require(all(set(days)<=set(cal) for days in available.values()),"CACHE_SCOPE")
    rows=[]
    for i in range(len(cal)-tail,len(cal)):
        for m in MARKETS:
            price={s for (market,s),z in bars.items() if market==m and np.all(z[i,:2]>0)}
            t=tech.get((m,cal[i]),set())
            n={s for (market,s),z in chips.items() if market==m and np.isfinite(z[i-1]).all()}
            j=joined.get((m,cal[i]),set())
            require(t<=price and j==t&n,"TAIL_JOIN_PARITY")
            missing=dependencies(cal,i,available[m])
            require(not missing or not n,"CACHE_WINDOW_PARITY")
            rows.append({"market":m,"date":cal[i],"chip_source_date":cal[i-1],
                "positive_price_rows":len(price),"positive_volume_price_rows":sum(
                    int(z[i,2]>0) for (market,s),z in bars.items() if market==m and s in price),
                "technical_rows":len(t),
                "normalized_prior_chip_rows":len(n),"joined_feature_rows":len(j),
                "technical_without_prior_chip":len(t-n),"prior_chip_without_technical":len(n-t),
                "price_without_technical":len(price-t),
                "missing_institutional_cache_dates":missing,
                "joined_status":"FEATURE_CANDIDATES" if len(j)>=10 else "NO_USABLE_COHORT",
                "source_availability_verified":False,"eligible_roster_verified":False})
    common=[day for day in cal[-tail:] if all(any(r["market"]==m and r["date"]==day
        and r["joined_feature_rows"]>=10 for r in rows) for m in MARKETS)]
    latest={}
    for m in MARKETS:
        group=[r for r in rows if r["market"]==m]
        latest[m]={"latest_positive_price_date":max((r["date"] for r in group if r["positive_price_rows"]),default=None),
            "latest_technical_date":max((r["date"] for r in group if r["technical_rows"]),default=None),
            "latest_joined_cohort_date":max((r["date"] for r in group if r["joined_feature_rows"]>=10),default=None),
            "latest_institutional_cache_date":max(available[m],default=None),
            "missing_cache_dates_for_cutoff":group[-1]["missing_institutional_cache_dates"],
            "cutoff_rows":group[-1]}
    return {"tail_rows":rows,"latest":latest,"latest_common_feature_date":max(common,default=None),
        "recent_common_feature_dates":len(common),"tail_reference_sessions":tail,
        "missing_cache_dates_union":{m:sorted({day for r in rows if r["market"]==m
            for day in r["missing_institutional_cache_dates"]}) for m in MARKETS}}

def run(root,supplement,key,parent_path):
    parent=c.b.a.pinned(parent_path,PARENT_SHA,4*1024*1024)
    require(parent["status"]=="V113C_HISTORICAL_INFERENCE_REPLAY_COMPLETE"
        and parent["frozen_artifact_sha256"]==v.ARTIFACT_SHA
        and parent["matched_matrix_sha256"]==v.d.MATRIX_SHA
        and parent["historical_signal_date"]=="2026-11-20"
        and parent["scored_feature_rows"]==1457 and parent["rank_and_score_parity"] is True
        and parent["historical_replay_only"] is True and parent["model_release"]=="BLOCKED"
        and parent["trade_authorized"] is False and parent["actual_predictions_issued"]==0,
        "PARENT_GATE")
    cal=list(c.load_frozen_calendar(root,supplement))
    require(len(cal)==1216 and cal[-1]==a.CUTOFF.isoformat(),"CALENDAR")
    tail=set(cal[-TAIL:]);tech=defaultdict(set);joined=defaultdict(set)
    h=hashlib.sha256();counts=Counter();previous=None;diag=None
    def pair(raw,adj):
        m,s,day=adj[:3]
        if day in tail:
            require(raw[:3]==adj[:3] and s not in tech[m,day],"TECH_IDENTITY")
            tech[m,day].add(s)
    def receive(m,s,day,source,x,y):
        nonlocal previous
        k=m,s,day
        require(previous is None or k>previous,"JOIN_ORDER")
        previous=k
        c.update_hash(h,[m,s,day,source,x.tolist()])
        counts[m]+=1
        if day in tail:
            require(source==cal[cal.index(day)-1] and s not in joined[m,day],"JOIN_IDENTITY")
            joined[m,day].add(s)
    def complete(j,available):
        nonlocal diag
        diag=diagnose(cal,tech,joined,j.c.bars,j.chips,available)
    proof=c.join_run(root,cal,key,on_lag1=receive,on_pair_audit=pair,on_complete_audit=complete)
    lag=next(r for r in proof["scenarios"] if r["lag_reference_sessions"]==1)
    require(h.hexdigest()==lag["keyed_feature_sha256"]==c.FEATURE_SHA
        and sum(counts.values())==lag["joined_rows"]==c.TOTAL
        and all(counts[m]==c.COUNTS[m][0] for m in MARKETS),"JOIN_PIN")
    require(diag is not None and diag["latest_common_feature_date"]==parent["historical_signal_date"],"COMMON_DATE_PARITY")
    for r in parent["cohorts"]:
        require(len(joined[r["market"],r["date"]])==r["cohort_rows"],"PARENT_COHORT_PARITY")
    return {"status":"V113D_TAIL_COVERAGE_AUDIT_COMPLETE","parent_sha256":PARENT_SHA,
        "baseline_feature_sha256":c.FEATURE_SHA,"historical_research_rows":c.TOTAL,
        "calendar_cutoff":cal[-1],**diag,"label_filter_used_for_cohort":False,
        "incremental_source_retrieval_executed":False,"incremental_factor_recomputation_executed":False,
        "source_availability_verified":False,"eligible_roster_verified":False,
        "approved_training_rows":0,"approved_total_return_rows":0,"model_fit_runs":0,
        "actual_predictions_issued":0,"http_requests":0,"production_neon_writes":0,
        "line_messages_sent":0,"orders_submitted":0,"trade_authorized":False,"model_release":"BLOCKED"}

def main():
    ap=argparse.ArgumentParser(description=__doc__)
    for name in ("root","calendar-supplement","vault","parent","output"):
        ap.add_argument("--"+name,type=Path,required=True)
    x=ap.parse_args();root=x.root.absolute();out=x.output.absolute()
    require(all(q.absolute().parent==root for q in (x.calendar_supplement,x.parent,out))
        and not any(p._is_reparse(q) or not q.is_dir() or (q/".git").exists() for q in (root,*root.parents))
        and out.suffix==".json" and not out.exists() and not out.is_symlink(),"PRIVATE_SCOPE")
    from scripts.twse_archive_key_vault import load_archive_key_hex
    key=load_archive_key_hex(x.vault)
    try:r=run(root,x.calendar_supplement.absolute(),key,x.parent.absolute())
    finally:del key
    p.write_json(out,r)
    print(json.dumps({k:v for k,v in r.items() if k!="tail_rows"},ensure_ascii=False,indent=2,allow_nan=False))
    print(out)

if __name__=="__main__":main()
