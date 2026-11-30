"""Fixed-policy rolling Ridge comparison; retrospective exploratory research only."""
import argparse
from bisect import bisect_left
from collections import Counter
import json
import math
from pathlib import Path
import numpy as np
from scripts.v51_paired_ridge_research import load_cohort,fit,ic,HORIZONS,RAW_HASH,ADJ_HASH
from scripts.v51_issuer_depth import load_frozen_calendar,EXPECTED_HASH

LOOKBACK=252
POLICIES=("annual_fixed","expanding_refit","rolling_252_refit")
SLIPPAGE=(0,10,30)
FEE=14.25
TAX=30

class Moments:
    """Prefix sufficient statistics; query only labels matured strictly before signal."""
    def __init__(self,cohort,h):
        if h not in HORIZONS:
            raise ValueError("HORIZON")
        self.h=h
        self.days=sorted(cohort.days)
        self.prefix=np.zeros((len(self.days)+1,171),dtype=np.float64)
        col=24+HORIZONS.index(h)
        for j,i in enumerate(self.days,1):
            a=cohort.matrix(i)
            valid=np.isfinite(a[:,col])
            x=a[valid,12:24]
            y=np.clip(a[valid,col],-.5,.5)
            self.prefix[j]=self.prefix[j-1]+np.concatenate((
                [len(y),int(len(y)>0)],x.sum(axis=0),(x.T@x).ravel(),x.T@y,[y.sum()]))
    def fit(self,signal,lookback=None):
        if lookback is not None and lookback!=LOOKBACK:
            raise ValueError("LOOKBACK_POLICY")
        # Training signal indices in [signal-h-lookback, signal-h).
        # For rolling, this is exactly 252 possible matured signal sessions.
        hi=bisect_left(self.days,signal-self.h)
        lo=0 if lookback is None else bisect_left(self.days,signal-self.h-lookback)
        v=self.prefix[hi]-self.prefix[lo]
        n,dates=int(v[0]),int(v[1])
        if dates<60 or n<1000:
            return None
        sx=v[2:14]
        xx=v[14:158].reshape(12,12)
        xy=v[158:170]
        # Layout: 2 counts + 12 sums + 144 crossproducts + 12 cross-y + 1 y sum.
        sy=v[-1]
        mean=sx/n
        cov=xx-n*np.outer(mean,mean)
        std=np.sqrt(np.maximum(np.diag(cov)/n,0))
        std=np.where(std<1e-10,1.,std)
        w=np.linalg.solve(cov/np.outer(std,std)+2*np.eye(12),(xy-sx*sy/n)/std)
        if not np.all(np.isfinite(w)):
            raise ValueError("NONFINITE_FIT")
        return mean,std,w,sy/n,n,dates

def net(gross,slippage):
    # Same proportional round-trip scenario as research_execution_costs.
    # No actual fills, lot size, minimum brokerage or historical fee validation.
    return (1+gross)*(1-(FEE+TAX+slippage)/10000)/(1+(FEE+slippage)/10000)-1

def compare(cohort,start,end,h,moments):
    counts={p:Counter() for p in POLICIES}
    ics={p:[] for p in POLICIES}
    returns={p:[] for p in POLICIES}
    windows=[]
    fixed=moments.fit(start)
    if fixed is None:
        raise ValueError("INSUFFICIENT_ANNUAL_TRAIN")
    col=24+HORIZONS.index(h)
    for i in range(start,end,h+1):
        if i+h>=end:
            break
        for c in counts.values():
            c["scheduled_windows"]+=1
        if i not in cohort.days:
            for c in counts.values():
                c["no_feature_cohort"]+=1
            continue
        models={"annual_fixed":fixed,"expanding_refit":moments.fit(i),
                "rolling_252_refit":moments.fit(i,LOOKBACK)}
        # Do not compare policies on different eligible test windows.
        if any(v is None for v in models.values()):
            for c in counts.values():
                c["insufficient_shared_training_window"]+=1
            continue
        a=cohort.matrix(i)
        y=a[:,col]
        valid=np.isfinite(y)
        common={"signal":cohort.calendar[i],"exit":cohort.calendar[i+h],
                "cohort_rows":len(y),"missing_label_rows":int((~valid).sum()),"models":{}}
        for name,model in models.items():
            mean,std,w,b,n,dates=model
            pred=(a[:,12:24]-mean)/std@w+b
            if not np.all(np.isfinite(pred)):
                raise ValueError("NONFINITE_PREDICTION")
            c=counts[name]
            c["prediction_rows"]+=len(y)
            c["missing_label_rows"]+=int((~valid).sum())
            selected=np.argsort(-pred,kind="stable")[:max(1,math.ceil(len(y)*.2))]
            c["selected_rows"]+=len(selected)
            c["selected_missing_label_rows"]+=int((~valid[selected]).sum())
            score=ic(pred[valid],y[valid])
            if score is not None:
                ics[name].append(score)
            row={"training_rows":n,"training_dates":dates,"rank_ic_complete_case":score,
                 "selected_missing_label_rows":int((~valid[selected]).sum())}
            if valid.all():
                c["complete_cohort_windows"]+=1
                gross=float(y[selected].mean())
                bench=float(y.mean())
                returns[name].append((gross,bench))
                row["raw_gross"]=gross
                row["raw_excess"]=gross-bench
            else:
                c["incomplete_cohort_windows"]+=1
            common["models"][name]=row
        windows.append(common)
    avg=lambda x:float(np.mean(x)) if len(x) else None
    reports={}
    for name in POLICIES:
        rr=returns[name]
        ii=ics[name]
        reports[name]={"counts":dict(counts[name]),"ic_windows":len(ii),
            "mean_complete_case_rank_ic":avg(ii),
            "positive_ic_fraction":avg([v>0 for v in ii]),
            "mean_raw_gross_complete_windows":avg([g for g,b in rr]),
            "mean_raw_excess_complete_windows":avg([g-b for g,b in rr]),
            "cost_scenarios":[{"slippage_each_way_bps":s,
                "mean_net_scenario_return":avg([net(g,s) for g,b in rr]),
                "mean_net_scenario_excess":avg([net(g,s)-net(b,s) for g,b in rr])} for s in SLIPPAGE]}
    return {"horizon":h,"models":reports,"windows":windows}

def run(root,calendar,key):
    cohort=load_cohort(root,calendar,key)
    results=[]
    for h in HORIZONS:
        moments=Moments(cohort,h)
        for year in ("2025","2026"):
            start=next(i for i,d in enumerate(calendar) if d.startswith(year))
            end=max(i for i,d in enumerate(calendar) if d.startswith(year))+1
            report=compare(cohort,start,end,h,moments)
            # Reproduce previous annual reference baseline before comparing.
            expected={("2025",5):.05718205540063128,("2025",20):.01879861391828016,
                      ("2026",5):-.05705438574712448,("2026",20):-.0617212627375648}[year,h]
            actual=report["models"]["annual_fixed"]["mean_complete_case_rank_ic"]
            if actual is None or abs(actual-expected)>1e-8:
                raise ValueError("ANNUAL_BASELINE_DRIFT")
            results.append({"year":year,**report})
    return {"status":"ADAPTIVE_RIDGE_EXPLORATORY_COMPARISON_COMPLETE",
            "pair_counts":dict(cohort.counts),"paired_raw_sha256":RAW_HASH,
            "reference_scenario_sha256":ADJ_HASH,"calendar_sha256":EXPECTED_HASH,
            "rolling_mature_signal_sessions":LOOKBACK,"fixed_ridge_lambda":2,
            "refit_only_on_scheduled_signal_dates":True,"training_label_exit_strictly_before_fit":True,
            "cost_assumptions":{"fee_each_way_bps":FEE,"sell_tax_bps":TAX,"slippage_each_way_bps":SLIPPAGE},
            "results":results,"annual_baseline_reproduced":True,"raw_price_labels_only":True,
            "missing_labels_not_imputed":True,"complete_cohort_returns_only":True,
            "cost_scenarios_not_execution_simulation":True,"minimum_fee_not_modelled":True,
            "historical_point_in_time_verified":False,"survivorship_bias_present":True,
            "test_years_previously_examined":True,"true_prospective_holdout":False,
            "no_policy_selected_for_release":True,"approved_training_rows":0,
            "approved_total_return_rows":0,"production_neon_writes":0,"line_messages_sent":0,
            "http_requests":0,"model_release":"BLOCKED"}

if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--root",type=Path,required=True)
    p.add_argument("--calendar-supplement",type=Path,required=True)
    p.add_argument("--vault",type=Path,required=True)
    a=p.parse_args()
    from scripts.twse_archive_key_vault import load_archive_key_hex
    calendar=load_frozen_calendar(a.root,a.calendar_supplement)
    key=load_archive_key_hex(a.vault)
    try:
        print(json.dumps(run(a.root,calendar,key),indent=2,allow_nan=False))
    finally:
        del key
