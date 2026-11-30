"""Fixed lag-1 research replay; no tuning, release or persisted prediction."""
import argparse
from array import array
from collections import Counter
import hashlib
import json
from pathlib import Path
import numpy as np
from scripts.v51_expanded_chip_join import run as join_run
from scripts.v51_daily_chip_research import compare,fit,MODELS,WIDTH
from scripts.v51_integrated_ridge_research import cross_rank
from scripts.v51_paired_ridge_research import HORIZONS
from scripts.v51_institutional_daily_windows import update_hash
from scripts.v51_issuer_depth import load_frozen_calendar

FEATURE_SHA="845d944cb4830c5b34a2008695e5eaeb246d88d0836d91cfd3d2b27ca7206ebc"
COUNTS={"twse":(643810,643511,628775),"tpex":(361254,361050,352689)}
TOTAL=1005064

class Panel:
    def __init__(self,calendar):
        self.calendar=calendar
        self.index={d:i for i,d in enumerate(calendar)}
        self.groups={}
        self.counts=Counter()
        self.sha=hashlib.sha256()
        self.previous=None
    def receive(self,m,s,d,source,x,y):
        k=m,s,d
        i=self.index[d]
        if m not in COUNTS or s in ("1589","1808") or self.previous is not None and k<=self.previous or i<1 or source!=self.calendar[i-1]:
            raise ValueError("LAG_IDENTITY")
        self.previous=k
        x=np.asarray(x,dtype=float)
        y=np.asarray(y,dtype=float)
        if x.shape!=(15,) or not np.isfinite(x).all() or y.shape!=(2,) or np.isinf(y).any():
            raise ValueError("VECTOR")
        self.groups.setdefault(i,array("d")).extend([*x,*y])
        self.counts[m,"rows"]+=1
        for h,v in zip(HORIZONS,y):
            self.counts[m,str(h)]+=int(np.isfinite(v))
        update_hash(self.sha,[m,s,d,source,x.tolist()])
    def finish(self,proof):
        r=next(s for s in proof["scenarios"] if s["lag_reference_sessions"]==1)
        if (r["joined_rows"],r["common_market_dates"],r["either_market_dates"],r["keyed_feature_sha256"])!=(TOTAL,790,810,FEATURE_SHA) or self.sha.hexdigest()!=FEATURE_SHA:
            raise ValueError("PINNED_FEATURE_DRIFT")
        for m,p in COUNTS.items():
            a=r["markets"][m]
            if (a["joined_rows"],a["complete_raw_label_5"],a["complete_raw_label_20"])!=p or tuple(self.counts[m,k] for k in ("rows","5","20"))!=p:
                raise ValueError("PINNED_LABEL_DRIFT")
        days={}
        small=0
        for i,v in sorted(self.groups.items()):
            a=np.frombuffer(v,dtype=np.float64).reshape(-1,WIDTH)
            if len(a)<10:
                small+=len(a)
                continue
            a[:,:15]=cross_rank(a[:,:15])
            days[i]=a
        if sum(map(len,days.values()))+small!=TOTAL or len(self.groups)!=810:
            raise ValueError("PANEL_CONSERVATION")
        return days,{"research_rows":sum(map(len,days.values())),"research_dates":len(days),
                     "small_cohort_excluded_rows":small,"keyed_feature_sha256":FEATURE_SHA}

def train_digest(days,calendar,start,h,cols):
    mu,std,w,b,n,nd=fit(days,start,h,cols)
    payload={"features":cols,"horizon":h,"training_end_exclusive_index":start,
             "mean":mu.tolist(),"std":std.tolist(),"weights":w.tolist(),"intercept":b}
    sha=hashlib.sha256(json.dumps(payload,sort_keys=True,separators=(",",":"),allow_nan=False).encode()).hexdigest()
    eligible=[i for i,a in days.items() if i+h<start and np.isfinite(a[:,15+HORIZONS.index(h)]).any()]
    if not eligible or len(eligible)!=nd or max(eligible)+h>=start:
        raise ValueError("MATURITY")
    return {"training_rows":n,"training_dates":nd,"last_training_signal":calendar[max(eligible)],
            "last_training_exit":calendar[max(eligible)+h],"coefficient_sha256":sha}

def evaluate(days,calendar):
    results=[]
    for year in ("2025","2026"):
        start=next(i for i,d in enumerate(calendar) if d.startswith(year))
        end=max(i for i,d in enumerate(calendar) if d.startswith(year))+1
        for h in HORIZONS:
            results.append({"year":year,"horizon":h,**compare(days,calendar,start,end,h)})
    # Latest research fit uses only labels maturing by the saved final session.
    # No scoring or persistence; this digest is not a deployable artifact.
    fits=[]
    for h in HORIZONS:
        for m,cols in MODELS.items():
            fits.append({"model":m,"horizon":h,**train_digest(days,calendar,len(calendar),h,cols)})
    return results,fits

def run(root,calendar,key):
    p=Panel(calendar)
    proof=join_run(root,calendar,key,on_lag1=p.receive)
    days,meta=p.finish(proof)
    results,fits=evaluate(days,calendar)
    return {"status":"EXPANDED_LAG1_FIXED_RESEARCH_COMPLETE",**meta,
            "results":results,"latest_research_fit_digests":fits,
            "latest_saved_session":calendar[-1],"fixed_ridge_lambda":2,
            "model_fit_runs":12,"hyperparameter_search_runs":0,"model_selected":False,
            "same_cohort_for_both_models":True,"lag_reference_sessions":1,
            "historical_publication_time_verified":False,"stored_volume_unit_not_independently_verified":True,
            "tpex_positional_schema_research_only":True,"test_years_previously_examined":True,
            "true_prospective_holdout":False,"survivorship_bias_present":True,
            "raw_price_labels_only":True,"cost_scenario_not_actual_execution":True,
            "complete_window_returns_subject_to_selection_bias":True,
            "model_artifacts_persisted":0,"approved_training_rows":0,"approved_total_return_rows":0,
            "http_requests":0,"production_neon_writes":0,"line_messages_sent":0,"model_release":"BLOCKED"}

if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--root",type=Path,required=True)
    p.add_argument("--calendar-supplement",type=Path,required=True)
    p.add_argument("--vault",type=Path,required=True)
    a=p.parse_args()
    from scripts.twse_archive_key_vault import load_archive_key_hex
    key=load_archive_key_hex(a.vault)
    try:
        print(json.dumps(run(a.root,load_frozen_calendar(a.root,a.calendar_supplement),key),indent=2,allow_nan=False))
    finally:
        del key
