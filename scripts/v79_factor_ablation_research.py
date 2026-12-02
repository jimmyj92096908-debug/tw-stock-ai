"""Fixed leave-one-factor-out Ridge research; no model or factor selection."""
import argparse
import json
import math
from pathlib import Path
import numpy as np
from scripts.v78_individual_factor_diagnostics import NAMES,WINDOWS
from scripts.v51_expanded_chip_fixed_research import Panel,TOTAL,FEATURE_SHA
from scripts.v51_expanded_chip_join import run as join_run
from scripts.v51_issuer_depth import load_frozen_calendar
from scripts.v51_daily_chip_research import fit
from scripts.v51_probability_calibration import schedule,scores
from scripts.v51_paired_ridge_research import ic
from scripts.v68_partial_position_research import position_stats,require
from scripts.v70_net_win_classification import summarize_group
from scripts.v69_fixed_model_attribution import check_stats,V68_FILE,V60_SHA
from scripts.v67_validation_research_bounds import read_local
from scripts.v51_continuation_seed import _is_reparse
from scripts.v60_allocation_research import SLIPS

PARENT="v78-local-acceptance-20261203-041240-386.json"
BASELINE="v69-local-acceptance-20261202-154415-015.json"
TRAINING_COUNTS={5:(429147,371),20:(409765,356)}
FULL="full15"
VARIANTS={FULL:list(range(15)),**{"omit_"+n:[j for j in range(15) if j!=i] for i,n in enumerate(NAMES)}}

def evaluate(a,h,model,cols):
    require(h in (5,20) and a.ndim==2 and a.shape[1]==17 and len(a)>=10
            and np.isfinite(a[:,:15]).all() and not np.isinf(a[:,15:]).any(),"COHORT")
    y=a[:,15+(5,20).index(h)]
    p=scores(model,a,cols)
    valid=np.isfinite(y)
    idx=np.argsort(-p,kind="stable")[:math.ceil(len(y)*.2)]
    return {"rank_ic":ic(p[valid],y[valid]),
            "stats":{str(s):position_stats(y,idx,s) for s in SLIPS}},idx

def equal_optional(a,b):
    return (a is None and b is None) or (a is not None and b is not None and math.isclose(a,b,rel_tol=1e-8,abs_tol=1e-10))

def paired_delta(full,omit):
    require(full["selected"]==omit["selected"],"SELECTION_COUNT")
    if not full["known"] or not omit["known"]:
        return None
    return full["net_sum"]/full["known"]-omit["net_sum"]/omit["known"]

def mean(values):
    v=[x for x in values if x is not None]
    return {"windows":len(v),"mean":float(np.mean(v)) if v else None,
            "positive_fraction":float(np.mean(np.array(v)>0)) if v else None}

def summarize(rows,name):
    a=[r["variants"][name] for r in rows]
    b=[r["variants"][FULL] for r in rows]
    return {"rank_ic":mean([r["rank_ic"] for r in a]),
            "full_minus_variant_rank_ic":mean([x["rank_ic"]-y["rank_ic"] if x["rank_ic"] is not None and y["rank_ic"] is not None else None for x,y in zip(b,a,strict=True)]),
            "selection_overlap_fraction":mean([r["overlap_with_full_fraction"] for r in a]),
            "groups":{str(s):summarize_group([r["stats"][str(s)] for r in a]) for s in SLIPS},
            "full_minus_variant_mean_net":{str(s):mean([paired_delta(x["stats"][str(s)],y["stats"][str(s)])
                                         for x,y in zip(b,a,strict=True)]) for s in SLIPS}}

def training_reference(obj,digest,baseline):
    # V69 checked these fields against V68 but did not serialize them.
    require(digest==baseline["v68_local_report_sha256"],"V68_PARENT_HASH")
    require(obj["status"]=="V68_PARTIAL_POSITION_RESEARCH_COMPLETE"
            and obj["parent_sha256"]==V60_SHA and obj["research_rows"]==TOTAL
            and obj["research_dates"]==810 and obj["keyed_feature_sha256"]==FEATURE_SHA
            and obj["approved_training_rows"]==obj["approved_total_return_rows"]==0
            and obj["model_release"]=="BLOCKED" and obj["trade_authorized"] is False,"V68_SCOPE")
    results=obj["results"]
    counts={v["horizon"]:(v["training_rows"],v["training_dates"]) for v in results}
    require(len(results)==2 and counts==TRAINING_COUNTS
            and all(type(n) is int for pair in counts.values() for n in pair),"V68_TRAINING_COUNTS")
    return counts

def load_parents(root):
    p,d=read_local(root,PARENT)
    b,db=read_local(root,BASELINE)
    for obj,status in ((p,"V78_INDIVIDUAL_FACTOR_DIAGNOSTICS_COMPLETE"),(b,"V69_FIXED_MODEL_ATTRIBUTION_COMPLETE")):
        require(obj["status"]==status and obj["research_rows"]==TOTAL and obj["research_dates"]==810
                and obj["keyed_feature_sha256"]==FEATURE_SHA and obj["model_release"]=="BLOCKED"
                and obj["trade_authorized"] is False and obj["approved_training_rows"]==obj["approved_total_return_rows"]==0,"PARENT_SCOPE")
    require(p["factor_names"]==list(NAMES) and p["factor_count"]==15 and p["model_fit_runs"]==0
            and p["no_factor_direction_or_weight_selected"] is True,"FACTOR_SCOPE")
    def index(obj):
        out={(e["year"],e["horizon"]):e for e in obj["results"]}
        require(len(obj["results"])==len(out)==4 and set(out)==set(WINDOWS),"PARENT_RESULTS")
        return out
    v68,d68=read_local(root,V68_FILE)
    counts=training_reference(v68,d68,b)
    return index(p),index(b),counts,{"v78":d,"v69":db,"v68":d68}

def experiment(days,calendar,parents,baseline,h,start,split,training_counts):
    models={name:fit(days,start,h,cols) for name,cols in VARIANTS.items()}
    require(len({m[-2:] for m in models.values()})==1,"TRAINING_PARITY")
    require(models[FULL][-2:]==training_counts[h],"BASELINE_TRAINING")
    out=[]
    for year,lo,hi in ((2025,start,split),(2026,split,len(calendar))):
        p,b=parents[year,h],baseline[year,h]
        ii=schedule(days,lo,hi,h)
        require(len(ii)==len(p["window_records"])==len(b["window_records"])==WINDOWS[year,h],"SCHEDULE")
        rows=[]
        for i,old,base in zip(ii,p["window_records"],b["window_records"],strict=True):
            a=days[i]
            y=a[:,15+(5,20).index(h)]
            require(all(r["signal_date"]==calendar[i] and r["exit_date"]==calendar[i+h]
                        and r["cohort_rows"]==len(a) and r["cohort_missing"]==int((~np.isfinite(y)).sum())
                        for r in (old,base)),"WINDOW_PARITY")
            variants={}
            full_idx=None
            for name,cols in VARIANTS.items():
                record,idx=evaluate(a,h,models[name],cols)
                if name==FULL:
                    full_idx=idx
                    require(equal_optional(record["rank_ic"],base["rank_ic"]["technical_chip15"]),"BASELINE_IC")
                    for s in SLIPS:
                        check_stats(record["stats"][str(s)],base["groups"]["technical_chip15_top"][str(s)])
                record["overlap_with_full_fraction"]=len(np.intersect1d(full_idx,idx))/len(idx)
                variants[name]=record
            rows.append({"signal_date":calendar[i],"exit_date":calendar[i+h],"variants":variants})
        out.append({"year":year,"horizon":h,"scheduled_windows":len(rows),
                    "training_rows":models[FULL][-2],"training_dates":models[FULL][-1],
                    "variants":{name:summarize(rows,name) for name in VARIANTS},"window_records":rows})
    return out

def run(root,supplement,key):
    p,b,counts,hashes=load_parents(root)
    calendar=load_frozen_calendar(root,supplement)
    require(calendar[-1]=="2026-11-27","CALENDAR_END")
    panel=Panel(calendar)
    proof=join_run(root,calendar,key,on_lag1=panel.receive)
    days,meta=panel.finish(proof)
    require(meta["research_rows"]==TOTAL and meta["keyed_feature_sha256"]==FEATURE_SHA
            and meta["small_cohort_excluded_rows"]==0,"PANEL_SCOPE")
    start=next(i for i,d in enumerate(calendar) if d.startswith("2025"))
    split=next(i for i,d in enumerate(calendar) if d.startswith("2026"))
    results=[r for h in (5,20) for r in experiment(days,calendar,p,b,h,start,split,counts)]
    return {"status":"V79_FACTOR_ABLATION_RESEARCH_COMPLETE",**meta,
            "source_report_sha256":hashes,"local_reports_not_independently_authenticated":True,
            "training_count_reference":"V68 report bound by V69 parent digest",
            "factor_names":list(NAMES),"model_fit_runs":32,"fixed_ridge_lambda":2,
            "training_label_clip":[-.5,.5],"training_labels_mature_before_2025":True,
            "factor_ablation_year_horizon_comparisons":60,
            "baseline_window_cost_parity_checks":sum(WINDOWS.values())*len(SLIPS),
            "results":results,"positive_delta_means_full_model_better":True,
            "same_training_and_prediction_cohort":True,"different_selected_stocks_not_paired_stock_effect":True,
            "rank_before_label_filter":True,"no_factor_removed_or_weight_selected_for_release":True,
            "historical_years_previously_examined":True,"true_prospective_holdout":False,
            "historical_publication_time_verified":False,"survivorship_bias_present":True,
            "raw_price_not_total_return":True,"known_only_outcomes_subject_to_missing_label_bias":True,
            "no_portfolio_performance_claim":True,"approved_training_rows":0,"approved_total_return_rows":0,
            "model_release":"BLOCKED","trade_authorized":False,"http_requests":0,
            "production_neon_writes":0,"line_messages_sent":0}

def main():
    p=argparse.ArgumentParser(description=__doc__)
    for n in ("root","calendar-supplement","vault","output"):
        p.add_argument("--"+n,type=Path,required=True)
    a=p.parse_args()
    root,out=a.root.absolute(),a.output.absolute()
    require(out.parent==root and out.suffix==".json" and not any(
        _is_reparse(x) or not x.is_dir() or (x/".git").exists() for x in (root,*root.parents)),"PRIVATE_OUTPUT_PATH")
    from scripts.twse_archive_key_vault import load_archive_key_hex
    k=load_archive_key_hex(a.vault)
    try:
        result=run(root,a.calendar_supplement.absolute(),k)
    finally:
        del k
    with out.open("x",encoding="utf-8") as f:
        json.dump(result,f,indent=2,allow_nan=False)
    print(json.dumps({**result,"results":[{**{k:v for k,v in r.items() if k not in ("variants","window_records")},
        "variants":{n:{"rank_ic":v["rank_ic"],"full_minus_variant_rank_ic":v["full_minus_variant_rank_ic"],
        "selection_overlap_fraction":v["selection_overlap_fraction"],"stats_10bps":v["groups"]["10"],
        "full_minus_variant_mean_net_10bps":v["full_minus_variant_mean_net"]["10"]}
        for n,v in r["variants"].items()}} for r in result["results"]]},indent=2,allow_nan=False))

if __name__=="__main__":
    main()
