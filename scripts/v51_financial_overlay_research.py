"""Pinned financial overlay tiers; compare without claiming historical vintage."""
import argparse
from collections import Counter
import json
import math
from pathlib import Path
import numpy as np
from scripts.v51_financial_overlay_audit import Overlay,PATHS,read,BASE,FUND,ALLOWED
from scripts.v51_integrated_ridge_research import load_panel
from scripts.v51_missing_aware_research import load_joined,transform,fit
from scripts.v51_missing_nonlinear_research import PINNED,sensitivity
from scripts.v51_nonlinear_factor_research import predict
from scripts.v51_paired_ridge_research import HORIZONS,ic
from scripts.v51_adaptive_ridge_research import net
from scripts.v51_issuer_depth import load_frozen_calendar

# Exact artifacts observed in the preceding owner's read-only audit.
SOURCES=(
 (0,"367f0e9ea12405a0eeae87f79f0b257514c191e4f82c732c3eadb5701ac5e26f",(("private_full_source_candidates",1515,FUND[2]),("private_conditional_exchange_candidates",8756,FUND[2]))),
 (1,"24b173d7758098fcc096270c65737c3f0439b4fe91de5f5d93ad7f6cb39f7643",(("private_q2_candidates",1164,FUND[2]),)),
 (3,"15f507221284f738db3eeb0d5152c385db516be7a0726447d17d92d23e136ec4",(("private_roe_candidates",1085,FUND[5]),)),
 (4,"f75e4113bbeb632999522d413f17777b1f6b245491f03f396d771ba596cb3bf1",(("private_eps_candidates",1165,FUND[1]),)),
 (9,"b17c6010b050ec9d4be469231971baf3153060d90328875fccc4c6d5a6909e70",(("private_revenue_candidates",2917,FUND[4]),)),
 (11,"7a6c644f48d29100f089ec0ece82b697fc9626b8e104a00ff2ac2a86bac802e8",(("private_roe_candidates",44,FUND[5]),)),
)
SOURCE_PANEL="34bb129e29a1b9b74c97af03f4d1e5a210fdbddf226b387536a6152b5a9fcfbd"
OVERLAY_HASH="497d7cb8e5f70e7fdb329f8a655526e113395c010a9bb89bd288f0a15ce465b3"
FEATURE_HASH="2a1dc2a2db789bff9bd6cfed90da50da60c544bd2c6f07d5d8c4494cc7e9e761"
TIERS=("exclude_conditional_cashflow","all_previous_repairs","all_plus_eps")

def prepare(root,calendar):
    tiers={k:Overlay(allowed=ALLOWED|{FUND[1]} if k==TIERS[2] else ALLOWED) for k in TIERS}
    diagnostics=Counter()
    for ix,sha,arrays in SOURCES:
        p=PATHS[ix]
        payload,meta=read(root,p)
        if (payload is None or meta["file_sha256"]!=sha or
            meta.get("source_panel_sha256")!=SOURCE_PANEL):
            raise ValueError("PINNED_REPAIR_ARTIFACT")
        for name,n,factor in arrays:
            rows=payload[name]
            if len(rows)!=n or any(not isinstance(r,dict) or r.get("factor")!=factor for r in rows):
                raise ValueError("PINNED_REPAIR_ARRAY")
            if ix==0:
                for r in rows:
                    flag=r.get("exchange_value_imputed")
                    if type(flag) is not bool:
                        raise ValueError("EXCHANGE_FLAG")
                    diagnostics[name+"_imputed_"+str(flag).lower()]+=1
            for k,a in tiers.items():
                if k==TIERS[0] and name=="private_conditional_exchange_candidates":
                    continue
                if k!=TIERS[2] and factor==FUND[1]:
                    continue
                a.add({name:rows},p)
    def receive(k,row,x):
        for a in tiers.values():
            a.consume(k,row,x)
    panel=load_panel(root,calendar,on_numeric=receive)
    reports={k:a.report() for k,a in tiers.items()}
    prev=reports[TIERS[1]]
    if (prev["overlay_sha256"]!=OVERLAY_HASH or len(tiers[TIERS[1]].accepted)!=15481
        or any(tuple(a.base)!=BASE for a in tiers.values()) or len(panel.seen)!=63291):
        raise ValueError("PREVIOUS_OVERLAY_DRIFT")
    if len(tiers[TIERS[0]].accepted)!=6725:
        raise ValueError("CONDITIONAL_EXCLUSION_DRIFT")
    for k,a in tiers.items():
        if int((a.numeric-a.base).sum())!=len(a.accepted):
            raise ValueError("CONSERVATION")
    if any(tiers[TIERS[2]].accepted.get(k)!=v for k,v in tiers[TIERS[1]].accepted.items()):
        raise ValueError("EPS_CHANGED_OTHER_FACTORS")
    return tiers,{"panel_rows":len(panel.seen),"tier_reports":reports,
                  "cashflow_exchange_imputation_flags":dict(diagnostics),
                  "historical_point_in_time_verified":False,"approved_training_rows":0,
                  "original_values_overwritten":0,"production_neon_writes":0,
                  "line_messages_sent":0,"http_requests":0,"model_release":"BLOCKED"}

def patch(keys,a,values):
    if a.ndim!=2 or a.shape!=(len(keys),23) or len(set(keys))!=len(keys):
        raise ValueError("KEYED_DAY")
    x=a.copy()
    counts=Counter()
    for i,k in enumerate(keys):
        for j,f in enumerate(FUND):
            t=k+(f,)
            if t in values:
                if np.isfinite(x[i,15+j]) or not math.isfinite(values[t]):
                    raise ValueError("OVERLAY_OVERWRITE")
                x[i,15+j]=values[t]
                counts[f]+=1
    return np.column_stack((transform(x[:,:21]),x[:,21:])),counts

def compare(cohorts,calendar,start,end,h):
    cols=list(range(27))
    models={k:fit(d,start,h,cols) for k,d in cohorts.items()}
    if any(m is None for m in models.values()) or len({m[-2:] for m in models.values()})!=1:
        raise ValueError("TRAIN_COHORT")
    original=cohorts["original"]
    schedule=[]
    for i in sorted(original):
        if start<=i and i+h<end and (not schedule or i>schedule[-1]+h):
            schedule.append(i)
    col=27+HORIZONS.index(h)
    records={k:[] for k in cohorts}
    for i in schedule:
        y=original[i][:,col]
        valid=np.isfinite(y)
        for k,d in cohorts.items():
            a=d[i]
            if not np.array_equal(a[:,col],y,equal_nan=True):
                raise ValueError("LABEL_DRIFT")
            p=predict(a[:,:27],models[k])
            selected=np.argsort(-p,kind="stable")[:max(1,math.ceil(len(y)*.2))]
            r={"ic":ic(p[valid],y[valid]),"net":None,"excess":None}
            if valid.all():
                g=float(y[selected].mean())
                r.update(net=net(g,10),excess=g-float(y.mean()))
            records[k].append(r)
    avg=lambda x:float(np.mean(x)) if x else None
    out={}
    for k,rows in records.items():
        values=[r["net"] for r in rows if r["net"] is not None]
        out[k]={"mean_rank_ic":avg([r["ic"] for r in rows if r["ic"] is not None]),
                "complete_windows":len(values),"mean_net_scenario":avg(values),
                "worst_net_scenario":min(values,default=None),
                "mean_raw_excess":avg([r["excess"] for r in rows if r["excess"] is not None])}
        if k!="original":
            paired=list(zip(rows,records["original"]))
            out[k]["paired_ic_delta"]=sensitivity([a["ic"]-b["ic"] for a,b in paired if a["ic"] is not None and b["ic"] is not None])
            out[k]["paired_net_delta"]=sensitivity([a["net"]-b["net"] for a,b in paired if a["net"] is not None and b["net"] is not None])
    n,nd=models["original"][-2:]
    return {"scheduled_windows":len(schedule),"training_rows":n,"training_dates":nd,"models":out}

def run(root,calendar,key):
    tiers,meta=prepare(root,calendar)
    cohorts={k:{} for k in tiers}
    applied={k:Counter() for k in tiers}
    def receive(i,keys,a):
        for k,t in tiers.items():
            cohorts[k][i],c=patch(keys,a,t.accepted)
            applied[k].update(c)
    original,base=load_joined(root,calendar,key,on_keyed_day=receive)
    if base["feature_sha256"]!=FEATURE_HASH or base["experiment_rows"]!=61989 or base["experiment_dates"]!=48 or any(set(d)!=set(original) for d in cohorts.values()):
        raise ValueError("PINNED_COHORT")
    cohorts={"original":original,**cohorts}
    results=[]
    for year in ("2025","2026"):
        start=next(i for i,d in enumerate(calendar) if d.startswith(year))
        end=max(i for i,d in enumerate(calendar) if d.startswith(year))+1
        for h in HORIZONS:
            r=compare(cohorts,calendar,start,end,h)
            nw,n,nd,_,i27,complete=PINNED[year,h]
            if ((r["scheduled_windows"],r["training_rows"],r["training_dates"])!=(nw,n,nd)
                or r["models"]["original"]["mean_rank_ic"] is None
                or abs(r["models"]["original"]["mean_rank_ic"]-i27)>1e-8
                or any(m["complete_windows"]!=complete for m in r["models"].values())):
                raise ValueError("BASELINE_DRIFT")
            results.append({"year":year,"horizon":h,**r})
    return {**meta,"status":"FINANCIAL_OVERLAY_EXPLORATORY_REPLAY_COMPLETE",
            "experiment_rows":61989,"experiment_dates":48,"applied_joined_cells":applied,"results":results,
            "same_original_pe_retained":True,"eps_repaired_without_derived_pe_recalculation":True,
            "source_vintage_unverified_for_all_tiers":True,"self_hash_not_source_authentication":True,
            "conditional_tier_not_approved":True,"raw_price_labels_only":True,
            "cost_scenario_not_actual_execution":True,"test_years_previously_examined":True,
            "true_prospective_holdout":False,"survivorship_bias_present":True,
            "complete_case_ic_subject_to_missing_label_bias":True,
            "complete_window_returns_subject_to_selection_bias":True,
            "training_labels_exit_strictly_before_test":True,"no_policy_selected_for_release":True}

if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--root",type=Path,required=True)
    p.add_argument("--calendar-supplement",type=Path,required=True)
    p.add_argument("--vault",type=Path)
    p.add_argument("--audit-only",action="store_true")
    a=p.parse_args()
    calendar=load_frozen_calendar(a.root,a.calendar_supplement)
    if a.audit_only:
        _,meta=prepare(a.root,calendar)
        r={**meta,"status":"FINANCIAL_OVERLAY_TIER_AUDIT_COMPLETE","model_fit_runs":0}
    else:
        if a.vault is None:
            p.error("--vault required")
        from scripts.twse_archive_key_vault import load_archive_key_hex
        key=load_archive_key_hex(a.vault)
        try:
            r=run(a.root,calendar,key)
        finally:
            del key
    print(json.dumps(r,indent=2,allow_nan=False))
