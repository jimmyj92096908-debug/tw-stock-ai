"""Descriptive regime stratification of existing historical classifier windows."""
import argparse
from collections import Counter,defaultdict
import hashlib
import json
import math
from pathlib import Path
import numpy as np
from scripts.v51_expanded_chip_fixed_research import Panel,FEATURE_SHA,TOTAL
from scripts.v51_expanded_chip_join import run as join_run
from scripts.v51_probability_calibration import schedule
from scripts.v51_issuer_depth import load_frozen_calendar
from scripts.v51_issuer_3416_cash_capture import write_json
from scripts.v51_continuation_seed import _is_reparse,read_bounded

REGIMES=("strong_breadth","mixed_breadth","weak_breadth")
MODELS=("linear","interaction")
def regime(n,up):
    if type(n) is not int or type(up) is not int or n<10 or not 0<=up<=n:
        raise ValueError("REGIME_COUNTS")
    # Fixed descriptive thresholds, no optimization.
    return REGIMES[0] if 5*up>=3*n else REGIMES[2] if 5*up<=2*n else REGIMES[1]

class Breadth:
    def __init__(self):
        self.counts=defaultdict(Counter)
    def receive(self,m,d,x):
        if m not in ("twse","tpex") or len(x)!=15 or not math.isfinite(x[1]) or x[1]<=-1:
            raise ValueError("REGIME_FEATURE")
        c=self.counts[d]
        c["rows"]+=1
        c["up"]+=int(x[1]>0)
        c[m]+=1
    def at(self,d):
        c=self.counts[d]
        n,up=c["rows"],c["up"]
        if c["twse"]+c["tpex"]!=n:
            raise ValueError("REGIME_CONSERVATION")
        return {"cohort_rows":n,"positive_20d_rows":up,"positive_20d_fraction":up/n,
                "twse_rows":c["twse"],"tpex_rows":c["tpex"],"regime":regime(n,up)}

def close(a,b):
    return math.isclose(a,b,rel_tol=1e-7,abs_tol=1e-10)

def summarize(rows):
    out={}
    for g in REGIMES:
        group=[r for r in rows if r["regime"]==g]
        r={"windows":len(group),"labeled_rows":sum(x["labeled"] for x in group),"models":{}}
        for k in MODELS:
            values=[x[k] for x in group]
            au=[x["auc"] for x in values if x["auc"] is not None]
            bs=[x["brier_improvement"] for x in values if x["brier_improvement"] is not None]
            r["models"][k]={"mean_window_auc":sum(au)/len(au) if au else None,
                "mean_window_brier_improvement":sum(bs)/len(bs) if bs else None,
                "windows_beating_constant":sum(v>0 for v in bs),"auc_windows":len(au)}
        out[g]=r
    return out

def stratify(days,calendar,breadth,report):
    if (report.get("status")!="FIXED_INTERACTION_DIRECTION_RESEARCH_COMPLETE"
        or report.get("keyed_feature_sha256")!=FEATURE_SHA or report.get("research_rows")!=TOTAL
        or report.get("prior_linear_metrics_reproduced") is not True
        or report.get("true_prospective_holdout") is not False or report.get("model_release")!="BLOCKED"):
        raise ValueError("REGIME_REPORT")
    if [r["horizon"] for r in report["results"]]!=[5,20]:
        raise ValueError("REGIME_HORIZONS")
    start=next(i for i,d in enumerate(calendar) if d.startswith("2026"))
    out=[]
    for result in report["results"]:
        h=result["horizon"]
        indices=schedule(days,start,len(calendar),h)
        rows=[]
        for k in MODELS:
            m=result[k]
            if m["horizon"]!=h or m["test_windows"]!=len(indices) or len(m["window_diagnostics"])!=len(indices):
                raise ValueError("REGIME_WINDOWS")
        for j,i in enumerate(indices):
            a=days[i]
            y=a[:,15+(5,20).index(h)]
            valid=np.isfinite(y)
            n=int(valid.sum())
            missing=len(y)-n
            row={"signal_date":calendar[i],"exit_date":calendar[i+h],"labeled":n,"missing":missing,**breadth.at(calendar[i])}
            if row["cohort_rows"]!=len(a):
                raise ValueError("REGIME_COHORT")
            for k in MODELS:
                w=result[k]["window_diagnostics"][j]
                if any(w[t]!=row[t] for t in ("signal_date","exit_date","labeled","missing")):
                    raise ValueError("REGIME_WINDOW_IDENTITY")
                u,v=w["auc"],w["brier_improvement"]
                if ((u is None)!=(len(np.unique(y[valid]>0))<2) or u is not None and not 0<=u<=1
                    or (v is None)!=(n==0) or v is not None and not -1<=v<=1):
                    raise ValueError("REGIME_METRIC")
                row[k]={"auc":u,"brier_improvement":v}
            rows.append(row)
        for k in MODELS:
            m=result[k]
            bs=[r[k]["brier_improvement"] for r in rows if r[k]["brier_improvement"] is not None]
            au=[r[k]["auc"] for r in rows if r[k]["auc"] is not None]
            n=sum(r["labeled"] for r in rows)
            weighted=sum(r["labeled"]*r[k]["brier_improvement"] for r in rows if r["labeled"])/n
            if (n!=m["test_labeled_rows"] or sum(r["missing"] for r in rows)!=m["test_missing_labels"]
                or not close(weighted,m["constant_baseline_test_metrics"]["brier"]-m["calibrated_test_metrics"]["brier"])
                or not close(sum(bs)/len(bs),m["mean_window_brier_improvement"])
                or not close(sum(au)/len(au),m["mean_window_auc"])
                or sum(v>0 for v in bs)!=m["windows_beating_baseline"]):
                raise ValueError("REGIME_AGGREGATE_PARITY")
        out.append({"horizon":h,"windows":len(rows),"by_regime":summarize(rows),"window_diagnostics":rows})
    return out

def run(root,calendar,key,report,report_sha):
    panel=Panel(calendar)
    breadth=Breadth()
    def receive(m,s,d,source,x,y):
        panel.receive(m,s,d,source,x,y)
        breadth.receive(m,d,x)
    proof=join_run(root,calendar,key,on_lag1=receive)
    days,meta=panel.finish(proof)
    if meta["research_rows"]!=TOTAL or meta["small_cohort_excluded_rows"]!=0 or sum(c["rows"] for c in breadth.counts.values())!=TOTAL:
        raise ValueError("REGIME_PANEL")
    return {"status":"MARKET_BREADTH_REGIME_DIAGNOSTIC_COMPLETE",**meta,
        "prior_report_raw_sha256":report_sha,"results":stratify(days,calendar,breadth,report),
        "regime_definition":"fraction of joined cohort with positive trailing 20-session reference-adjusted price return",
        "strong_threshold":.6,"weak_threshold":.4,"not_market_index_or_full_market_breadth":True,
        "regime_uses_pre_cross_rank_features":True,"no_future_label_used_for_regime":True,
        "historical_publication_time_verified":False,"survivorship_bias_present":True,
        "prior_report_arithmetic_checked_not_independently_refitted":True,
        "historical_test_previously_examined":True,"true_prospective_holdout":False,
        "descriptive_only_no_regime_policy_selected":True,"model_fit_runs":0,"new_predictions_issued":0,
        "approved_training_rows":0,"http_requests":0,"production_neon_writes":0,"line_messages_sent":0,
        "model_release":"BLOCKED","trade_authorized":False}

def main():
    p=argparse.ArgumentParser(description=__doc__)
    for n in ("root","calendar-supplement","vault","prior-report","output"):
        p.add_argument("--"+n,type=Path,required=True)
    a=p.parse_args()
    if (a.output.parent.resolve()!=a.root.resolve() or a.output.suffix!=".json" or a.output.exists()
        or a.output.is_symlink() or a.prior_report.parent.resolve()!=a.root.resolve()
        or any(_is_reparse(x) for x in (a.prior_report,a.root,*a.root.parents))):
        raise ValueError("REGIME_PATH")
    raw=read_bounded(a.prior_report,8*1024*1024)
    calendar=load_frozen_calendar(a.root,a.calendar_supplement)
    if calendar[-1]!="2026-11-27":
        raise ValueError("REGIME_REFERENCE")
    from scripts.twse_archive_key_vault import load_archive_key_hex
    key=load_archive_key_hex(a.vault)
    try:
        r=run(a.root,calendar,key,json.loads(raw),hashlib.sha256(raw).hexdigest())
    finally:
        del key
    write_json(a.output,r)
    print(json.dumps({**r,"results":[{k:v for k,v in x.items() if k!="window_diagnostics"} for x in r["results"]]},indent=2,allow_nan=False))

if __name__=="__main__":
    main()
