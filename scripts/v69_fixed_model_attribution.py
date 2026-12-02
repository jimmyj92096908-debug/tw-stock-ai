"""Fixed comparative research of technical/chip rankings, not a strategy selection.
2025 and already-inspected 2026 reported separately. No new predictions or approvals.
"""
import argparse
import json
import math
from pathlib import Path
import numpy as np
from scripts.v68_partial_position_research import position_stats,aggregate,require
from scripts.v67_validation_research_bounds import read_local
from scripts.v51_expanded_chip_fixed_research import Panel,TOTAL,FEATURE_SHA
from scripts.v51_expanded_chip_join import run as join_run
from scripts.v51_daily_chip_research import fit
from scripts.v51_probability_calibration import schedule,scores
from scripts.v51_paired_ridge_research import ic
from scripts.v51_issuer_depth import load_frozen_calendar
from scripts.v51_continuation_seed import _is_reparse
from scripts.v60_allocation_research import SLIPS

MODELS={"technical12":list(range(12)),"technical_chip15":list(range(15))}
GROUPS=("technical12_top","technical12_bottom","technical_chip15_top","technical_chip15_bottom","all_cohort")
V68_FILE="v68-local-acceptance-20261202-153526-291.json"
V60_SHA="37cec5331ca06e5d0942df80d87756c2a90fcbda031dee7d93878188bcfcc10e"
EXPECTED={5:(9196,9190,3235),20:(2729,2714,1028)}

def selections(p):
    p=np.asarray(p,float)
    require(p.ndim==1 and len(p)>=10 and np.isfinite(p).all(),"RANK_INPUT")
    n=math.ceil(len(p)*.2)
    order=np.argsort(-p,kind="stable")
    # Same stable top ranking as V68. Use opposite end of same order,
    # so even ties cannot cause top and bottom to overlap.
    return order[:n],order[-n:]

def check_stats(new,old):
    require(set(new)==set(old),"V68_KEYS")
    for k,v in new.items():
        z=old[k]
        if v is None:
            require(z is None,"V68_NULL")
        elif type(v) is int:
            require(type(z) is int and v==z,"V68_COUNT:"+k)
        else:
            require(type(z) in (int,float) and math.isclose(v,z,rel_tol=1e-8,abs_tol=1e-10),
                    "V68_VALUE:"+k)

def evaluate_window(a,models,h):
    y=a[:,15+(5,20).index(h)]
    valid=np.isfinite(y)
    selected={"all_cohort":np.arange(len(y))}
    correlations={}
    for name,cols in MODELS.items():
        p=scores(models[name],a,cols)
        top,bottom=selections(p)
        selected[name+"_top"]=top
        selected[name+"_bottom"]=bottom
        correlations[name]=ic(p[valid],y[valid])
    return {"cohort_rows":len(y),"cohort_missing":int((~valid).sum()),
            "rank_ic":correlations,
            "groups":{g:{str(s):position_stats(y,idx,s) for s in SLIPS}
                      for g,idx in selected.items()}}

def summarize(rows):
    require(bool(rows),"EMPTY_PERIOD")
    summaries={g:{str(s):aggregate([r["groups"][g][str(s)] for r in rows])
                  for s in SLIPS} for g in GROUPS}
    rank_ic={}
    for k in MODELS:
        values=[r["rank_ic"][k] for r in rows if r["rank_ic"][k] is not None]
        rank_ic[k]={"windows":len(values),"mean":float(np.mean(values)) if values else None,
                    "positive_fraction":float(np.mean(np.array(values)>0)) if values else None}
    # These differences compare available outcomes of different selections,
    # not actual executable portfolios or matched stock-level treatment effects.
    delta={}
    for k in ("technical12_top","technical_chip15_top","technical12_bottom","technical_chip15_bottom"):
        values=[]
        for r in rows:
            a=r["groups"][k]["10"]
            b=r["groups"]["all_cohort"]["10"]
            if a["known"] and b["known"]:
                values.append(a["net_sum"]/a["known"]-b["net_sum"]/b["known"])
        delta[k]={"windows":len(values),"mean_known_only_window_excess":float(np.mean(values)) if values else None}
    return {"scheduled_windows":len(rows),"rank_ic":rank_ic,"groups":summaries,
            "equal_window_diagnostic_excess_at_10bps":delta}

def experiment(days,calendar,h,parent):
    start=next(i for i,d in enumerate(calendar) if d.startswith("2025"))
    split=next(i for i,d in enumerate(calendar) if d.startswith("2026"))
    models={k:fit(days,start,h,cols) for k,cols in MODELS.items()}
    require(all(m[-2:]==(parent["training_rows"],parent["training_dates"])
                for m in models.values()),"TRAINING_PARITY")
    outputs=[]
    for year,lo,hi in ((2025,start,split),(2026,split,len(calendar))):
        rows=[]
        for i in schedule(days,lo,hi,h):
            require(i>=start and i+h<hi,"PERIOD_BOUNDARY")
            rows.append({"signal_date":calendar[i],"exit_date":calendar[i+h],
                         **evaluate_window(days[i],models,h)})
        summary=summarize(rows)
        if year==2025:
            old=parent["window_records"]
            require(len(rows)==len(old)==parent["scheduled_windows"],"V68_WINDOWS")
            for a,b in zip(rows,old,strict=True):
                require(a["signal_date"]==b["signal_date"] and a["exit_date"]==b["exit_date"]
                        and a["cohort_missing"]==b["cohort_missing_labels"],"V68_DATES")
                for s in SLIPS:
                    check_stats(a["groups"]["technical_chip15_top"][str(s)],b["slippage_bps_per_side"][str(s)])
            for s in SLIPS:
                check_stats(summary["groups"]["technical_chip15_top"][str(s)],parent["slippage_bps_per_side"][str(s)])
            a=summary["groups"]["technical_chip15_top"]["10"]
            require((a["selected"],a["known"],a["wins"])==EXPECTED[h],"V68_BASELINE_COUNTS")
        outputs.append({"year":year,"horizon":h,**summary,"window_records":rows})
    return outputs

def run(root,supplement,key):
    parent,digest=read_local(root,V68_FILE)
    require(parent["status"]=="V68_PARTIAL_POSITION_RESEARCH_COMPLETE"
            and parent["parent_sha256"]==V60_SHA and parent["keyed_feature_sha256"]==FEATURE_SHA
            and parent["research_rows"]==TOTAL and parent["research_dates"]==810
            and parent["approved_training_rows"]==parent["approved_total_return_rows"]==0
            and parent["model_release"]=="BLOCKED" and parent["trade_authorized"] is False,
            "V68_PARENT")
    calendar=load_frozen_calendar(root,supplement)
    require(calendar[-1]=="2026-11-27","CALENDAR_END")
    panel=Panel(calendar)
    proof=join_run(root,calendar,key,on_lag1=panel.receive)
    days,meta=panel.finish(proof)
    require(meta["research_rows"]==TOTAL and meta["small_cohort_excluded_rows"]==0,"PANEL_SCOPE")
    parents={r["horizon"]:r for r in parent["results"]}
    require(set(parents)=={5,20} and len(parent["results"])==2,"HORIZON_SCOPE")
    results=[x for h in (5,20) for x in experiment(days,calendar,h,parents[h])]
    return {"status":"V69_FIXED_MODEL_ATTRIBUTION_COMPLETE",**meta,
            "v68_local_report_sha256":digest,"v68_report_not_independently_authenticated":True,
            "results":results,"model_fit_runs":4,"training_matured_before_2025":True,
            "no_hyperparameter_search":True,"no_winner_selected":True,
            "bottom_rank_is_long_diagnostic_not_short_trade":True,
            "all_cohort_is_not_market_index":True,"raw_price_not_total_return":True,
            "known_only_statistics_subject_to_selection_bias":True,
            "historical_years_previously_examined":True,"true_prospective_holdout":False,
            "historical_publication_time_verified":False,"survivorship_bias_present":True,
            "no_imputation_or_replacement":True,"no_portfolio_performance_claim":True,
            "approved_training_rows":0,"approved_total_return_rows":0,"model_release":"BLOCKED",
            "trade_authorized":False,"http_requests":0,"production_neon_writes":0,"line_messages_sent":0}

def main():
    p=argparse.ArgumentParser(description=__doc__)
    for n in ("root","calendar-supplement","vault","output"):
        p.add_argument("--"+n,type=Path,required=True)
    a=p.parse_args()
    root,out=a.root.absolute(),a.output.absolute()
    require(out.parent==root and out.suffix==".json"
            and not any(_is_reparse(x) or not x.is_dir() or (x/".git").exists()
                        for x in (root,*root.parents)),"PRIVATE_OUTPUT_PATH")
    from scripts.twse_archive_key_vault import load_archive_key_hex
    key=load_archive_key_hex(a.vault)
    try:
        result=run(root,a.calendar_supplement.absolute(),key)
    finally:
        del key
    with out.open("x",encoding="utf-8") as f:
        json.dump(result,f,ensure_ascii=False,indent=2,allow_nan=False)
    # Compact terminal output; full cost grids and windows remain private.
    print(json.dumps({**result,"results":[{"year":r["year"],"horizon":r["horizon"],
          "scheduled_windows":r["scheduled_windows"],"rank_ic":r["rank_ic"],
          "groups_at_10bps":{k:v["10"] for k,v in r["groups"].items()},
          "equal_window_diagnostic_excess_at_10bps":r["equal_window_diagnostic_excess_at_10bps"]}
          for r in result["results"]]},indent=2,allow_nan=False))

if __name__=="__main__":
    main()
