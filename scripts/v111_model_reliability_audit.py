"""V111E: pinned retrospective reliability audit; no refit or model selection."""
import argparse
from collections import defaultdict
from datetime import date
import json
import math
from pathlib import Path
from statistics import mean, median
from scripts import v111_regime_interaction_research as d

c=d.c
p=d.p
require=d.require
REGIME_SHA="fc9ae26d34b915fc70d16ad467c11d4173e4d1f0c08bd7a7ed59dc01cec8f8a9"
MODELS=("base15","market21","regime36")
FOLDS=(("2025",5),("2025",20),("2026",5),("2026",20))
EPS=1e-10

def validate_window(r):
    n,missing,k,known=(r[x] for x in ("rows","missing_labels","selected","selected_known"))
    require(all(type(x) is int for x in (n,missing,k,known)) and n>=10
        and 0<=missing<=n and k==math.ceil(n*.2) and 0<=known<=k
        and k-known<=missing and known<=n-missing,"WINDOW_COUNTS")
    ic=r["rank_ic"]
    require(ic is None or type(ic) in (int,float) and math.isfinite(ic)
        and -1-EPS<=ic<=1+EPS and n-missing>=10,"IC_RANGE")
    net=r["complete_selected_mean_net"]
    require(set(net)=={str(k) for k in c.COSTS},"COST_KEYS")
    require(all((v is None and known<k) or (known==k and type(v) in (int,float)
        and math.isfinite(v) and v>=-1-EPS) for v in net.values()),"OUTCOME_SCOPE")

def index_windows(rows):
    result={}
    for r in rows:
        key=(r["date"],r["market"])
        require(key not in result and r["market"] in c.MARKETS
            and date.fromisoformat(r["date"]).isoformat()==r["date"],"WINDOW_KEY")
        validate_window(r)
        result[key]=r
    return result

def daily_summary(values):
    xs=[x for x in values]
    n=len(xs)
    require(all(math.isfinite(x) for x in xs),"FINITE")
    if not n:
        return {"dates":0,"mean":None,"median":None,"positive":0,"negative":0,
            "approximately_zero":0,"leave_one_date_out_min":None,"leave_one_date_out_max":None}
    loo=[(math.fsum(xs)-x)/(n-1) for x in xs] if n>1 else []
    return {"dates":n,"mean":mean(xs),"median":median(xs),
        "positive":sum(x>EPS for x in xs),"negative":sum(x<-EPS for x in xs),
        "approximately_zero":sum(abs(x)<=EPS for x in xs),
        "leave_one_date_out_min":min(loo) if loo else None,
        "leave_one_date_out_max":max(loo) if loo else None}

def compare_metric(rows,key,names):
    grouped=defaultdict(list)
    for row in rows:
        values=[key(row[m]) for m in names]
        if any(v is None for v in values):continue
        grouped[row["date"]].append(values)
    daily={day:{m:mean(v[j] for v in group) for j,m in enumerate(names)}
        for day,group in sorted(grouped.items())}
    return {"eligible_market_windows":sum(map(len,grouped.values())),
        "excluded_market_windows":len(rows)-sum(map(len,grouped.values())),
        "eligible_dates":len(daily),"all_dates":len({r["date"] for r in rows}),
        "model_absolute":{m:daily_summary([v[m] for v in daily.values()]) for m in names},
        "delta_vs_base15":{m:daily_summary([v[m]-v["base15"] for v in daily.values()])
            for m in names if m!="base15"}}

def audit_fold(base,regime):
    require(all(base[k]==regime[k] for k in ("year","horizon","training_rows","training_dates",
        "last_training_exit","evaluation_dates")) and base["status"]=="RETROSPECTIVE_COMPARISON_COMPLETE"
        and regime["baseline_window_replay_verified"] is True,"FOLD_PARITY")
    b=index_windows(base["models"]["base15"]["windows"])
    m=index_windows(base["models"]["market21"]["windows"])
    drows=regime["windows"]
    require(len(drows)==len(b)==len(m),"WINDOW_ROSTER")
    dbase=[{"date":r["date"],"market":r["market"],**r["base15"]} for r in drows]
    d.baseline_parity(dbase,base["models"]["base15"]["windows"])
    require(set(b)==set(m)=={(r["date"],r["market"]) for r in drows}
        and sorted({k[0] for k in b})==base["signal_dates"],"WINDOW_ROSTER")
    rows=[]
    for r in drows:
        k=r["date"],r["market"]
        a=r["regime36"];validate_window(a)
        require(r["regime"] in ("STRONG","WEAK","MIXED")
            and type(r["selection_overlap"]) in (int,float)
            and 0<=r["selection_overlap"]<=1,"REGIME_SCOPE")
        z={"base15":b[k],"market21":m[k],"regime36":a}
        require(all(tuple(v[q] for q in ("rows","missing_labels","selected"))==
            tuple(b[k][q] for q in ("rows","missing_labels","selected")) for v in z.values()),"COHORT_PARITY")
        rows.append({"date":k[0],"market":k[1],**z})
    # Preserve pairwise results and provide all-three matched comparison;
    # no filling absent returns, no treating incomplete windows as zero.
    pairs=("base15","regime36")
    ic=lambda r:r["rank_ic"]
    pair_ic=compare_metric(rows,ic,pairs)
    require(d.near(pair_ic["delta_vs_base15"]["regime36"]["mean"],
        regime["paired_rank_ic_delta"]["equal_date_weight"]["mean"]),"IC_REPLAY")
    net_pair={}
    net_all={}
    for cost in c.COSTS:
        key=lambda r:r["complete_selected_mean_net"][str(cost)]
        net_pair[str(cost)]=compare_metric(rows,key,pairs)
        net_all[str(cost)]=compare_metric(rows,key,MODELS)
        require(d.near(net_pair[str(cost)]["delta_vs_base15"]["regime36"]["mean"],
            regime["paired_complete_selected_net_delta"][str(cost)]["equal_date_weight"]["mean"]),"NET_REPLAY")
    missing={}
    for name in MODELS:
        n=sum(r[name]["selected"] for r in rows)
        known=sum(r[name]["selected_known"] for r in rows)
        missing[name]={"selected":n,"selected_known":known,"selected_missing":n-known,
            "complete_selected_windows":sum(r[name]["selected_known"]==r[name]["selected"] for r in rows)}
    return {"year":base["year"],"horizon":base["horizon"],"market_windows":len(rows),
        "evaluation_dates":base["evaluation_dates"],"missing_outcomes":missing,
        "pair_ic":pair_ic,"all_three_ic":compare_metric(rows,ic,MODELS),
        "pair_net":net_pair,"all_three_net":net_all}

def run(root,baseline,regime):
    root,baseline,regime=map(lambda q:Path(q).absolute(),(root,baseline,regime))
    require(root.is_dir() and baseline.parent==regime.parent==root
        and not any(p._is_reparse(q) or not q.is_dir() or (q/".git").exists()
            for q in (root,*root.parents)),"PRIVATE_SCOPE")
    a=c.b.a.pinned(baseline,d.PARENT_SHA,16*1024*1024)
    b=c.b.a.pinned(regime,REGIME_SHA,16*1024*1024)
    for r,status in ((a,"V111C_BASELINE_MARKET_RESEARCH_COMPLETE"),(b,"V111D_REGIME_INTERACTION_RESEARCH_COMPLETE")):
        require(r["status"]==status and r["matched_rows"]==c.TOTAL and r["matched_matrix_sha256"]==d.MATRIX_SHA
            and r["reference_sessions"]==1216 and r["model_fit_runs"]==8 and r["model_release"]=="BLOCKED"
            and r["model_selected"] is False and r["true_prospective_holdout"] is False
            and r["trade_authorized"] is False and r["model_artifacts_persisted"]==r["actual_predictions_issued"]==0
            and all(type(r[k]) is int and r[k]==0 for k in c.b.a.n.ZERO_FIELDS if k!="model_fit_runs"),"PARENT_GATE")
        require([(z["year"],z["horizon"]) for z in r["results"]]==list(FOLDS),"FOLD_ROSTER")
    require(b["parent_sha256"]==d.PARENT_SHA and b["baseline_windows_replayed"]==188
        and a["fields"]==list(c.FIELDS) and b["fields"]==list(d.FIELDS),"PARENT_LINEAGE")
    results=[audit_fold(x,y) for x,y in zip(a["results"],b["results"],strict=True)]
    require(sum(x["market_windows"] for x in results)==188
        and sum(x["evaluation_dates"] for x in results)==94,"AUDIT_COUNTS")
    return {"status":"V111E_MODEL_RELIABILITY_AUDIT_COMPLETE","baseline_sha256":d.PARENT_SHA,
        "regime_sha256":REGIME_SHA,"matched_matrix_sha256":d.MATRIX_SHA,"research_rows":c.TOTAL,
        "market_windows":188,"fold_date_slots":94,"results":results,
        "candidate_policy":"KEEP_BASE15_AS_RESEARCH_REFERENCE_NO_WINNER_SELECTED",
        "retrospective_only":True,"leave_one_date_out_is_descriptive":True,
        "missing_outcomes_imputed":False,"confidence_interval_claimed":False,
        "prospective_protocol_draft":{"status":"NOT_ACTIVATED",
            "before_first_signal":["freeze executable model and preprocessing hashes",
                "verify historical and live source availability and eligible roster",
                "register fixed horizons and nonoverlapping evaluation schedule",
                "capture timestamped predictions before outcomes are observable",
                "predefine missing outcomes and execution/corporate-action handling"],
            "no_retroactive_predictions":True,"reference_model":"base15",
            "challengers":["market21","regime36"],"horizons":[5,20],
            "no_parameter_changes_during_evaluation":True},
        "historical_availability_verified":False,"historical_roster_verified":False,
        "true_prospective_holdout":False,"raw_price_labels_only":True,"survivorship_bias_present":True,
        "model_selected":False,**{k:0 for k in c.b.a.n.ZERO_FIELDS},
        "model_artifacts_persisted":0,"actual_predictions_issued":0,"trade_authorized":False,"model_release":"BLOCKED"}

def main():
    ap=argparse.ArgumentParser(description=__doc__)
    for k in ("root","baseline","regime","output"):ap.add_argument("--"+k,type=Path,required=True)
    x=ap.parse_args();out=x.output.absolute()
    require(out.parent==x.root.absolute() and out.suffix==".json" and not out.exists()
        and not out.is_symlink(),"OUTPUT_SCOPE")
    r=run(x.root,x.baseline,x.regime)
    p.write_json(out,r)
    print(json.dumps({k:v for k,v in r.items() if k!="results"},ensure_ascii=False,indent=2,allow_nan=False))
    print(out)
if __name__=="__main__":main()
