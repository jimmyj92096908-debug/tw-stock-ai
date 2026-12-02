"""Replay fixed V60 selections and report finite raw-price position outcomes.
No missing-price imputation, selection replacement, economic label approval or release.
"""
import argparse
import json
import math
from pathlib import Path
import numpy as np
from scripts.v51_expanded_chip_fixed_research import Panel,TOTAL,FEATURE_SHA
from scripts.v51_expanded_chip_join import run as join_run
from scripts.v51_daily_chip_research import fit,WIDTH
from scripts.v51_probability_calibration import schedule,scores
from scripts.v51_adaptive_ridge_research import net
from scripts.v51_issuer_depth import load_frozen_calendar
from scripts.v51_continuation_seed import _is_reparse
from scripts.v60_allocation_research import window,SLIPS
from scripts.v67_validation_research_bounds import read_local,require

PARENT_SHA="37cec5331ca06e5d0942df80d87756c2a90fcbda031dee7d93878188bcfcc10e"
EXPECTED={5:(37,9196,6,14),20:(11,2729,15,1)}

def position_stats(y,selected,slip):
    y=np.asarray(y,float)
    selected=np.asarray(selected)
    require(y.ndim==1 and not np.isinf(y).any() and
            np.all(y[np.isfinite(y)]>-1) and selected.ndim==1 and
            selected.dtype.kind in "iu" and len(selected)>0 and
            len(set(selected.tolist()))==len(selected) and
            np.all((selected>=0)&(selected<len(y))) and slip in SLIPS,"POSITION_INPUT")
    z=y[selected]
    known=net(z[np.isfinite(z)],slip)
    require(np.isfinite(known).all(),"NONFINITE_NET")
    return {"selected":len(z),"known":len(known),"missing":len(z)-len(known),
            "wins":int((known>0).sum()),"losses":int((known<0).sum()),
            "zero":int((known==0).sum()),"gain_sum":float(known[known>0].sum()),
            "loss_abs_sum":float(-known[known<0].sum()),
            "net_sum":float(known.sum())}

def aggregate(rows):
    require(bool(rows),"EMPTY_RECORDS")
    total={k:sum(r[k] for r in rows) for k in rows[0]}
    n,k,w=total["selected"],total["known"],total["wins"]
    require(n>0 and k+total["missing"]==n and
            w+total["losses"]+total["zero"]==k,"CONSERVATION")
    return {**total,"known_fraction":k/n,
            "known_only_net_win_fraction":w/k if k else None,
            "all_selected_net_win_fraction_lower":w/n,
            "all_selected_net_win_fraction_upper":(w+n-k)/n,
            "known_only_mean_net":total["net_sum"]/k if k else None,
            "known_only_unweighted_profit_factor":
                total["gain_sum"]/total["loss_abs_sum"] if total["loss_abs_sum"]>0 else None}

def parity(a,b):
    for k in ("signal_date","exit_date","cohort_rows","selected_rows",
              "missing_labels","selected_missing_labels"):
        require(a[k]==b[k],"V60_WINDOW_PARITY:"+k)
    require(math.isclose(a["max_inverse_atr_sleeve_weight"],
                         b["max_inverse_atr_sleeve_weight"],rel_tol=1e-8,abs_tol=1e-10),
            "V60_WEIGHT_PARITY")
    require(set(a["results"])==set(b["results"]),"V60_COMPLETE_PARITY")
    for slip,x in a["results"].items():
        z=b["results"][slip]
        for k in ("selected_trades","selected_positive"):
            require(x[k]==z[k],"V60_WIN_PARITY:"+k)
        for k in ("benchmark","selected_gain_sum","selected_loss_abs_sum"):
            require(math.isclose(x[k],z[k],rel_tol=1e-8,abs_tol=1e-10),"V60_VALUE_PARITY:"+k)
        require(set(x["policies"])==set(z["policies"]),"V60_POLICY_KEYS")
        for k,v in x["policies"].items():
            require(math.isclose(v,z["policies"][k],rel_tol=1e-8,abs_tol=1e-10),"V60_POLICY_PARITY")

def experiment(days,atr,calendar,h,parent):
    start=next(i for i,d in enumerate(calendar) if d.startswith("2025"))
    end=next(i for i,d in enumerate(calendar) if d.startswith("2026"))
    cols=list(range(15))
    model=fit(days,start,h,cols)
    require((model[-2],model[-1])==(parent["training_rows"],parent["training_dates"])
            and parent["validation_policy"] is None,"V60_TRAIN_PARITY")
    indices=schedule(days,start,end,h)
    old=parent["validation_window_records"]
    require(len(indices)==len(old),"V60_SCHEDULE")
    out=[]
    for i,previous in zip(indices,old,strict=True):
        a=days[i]
        p=scores(model,a,cols)
        replay=window(a,atr[i],p,h,i,calendar)
        parity(replay,previous)
        y=a[:,15+(5,20).index(h)]
        selected=np.argsort(-p,kind="stable")[:math.ceil(len(y)*.2)]
        values={str(s):position_stats(y,selected,s) for s in SLIPS}
        require(values["10"]["missing"]==previous["selected_missing_labels"],"MISSING_PARITY")
        out.append({"signal_date":calendar[i],"exit_date":calendar[i+h],
                    "cohort_missing_labels":previous["missing_labels"],
                    "slippage_bps_per_side":values})
    summaries={str(s):aggregate([r["slippage_bps_per_side"][str(s)] for r in out]) for s in SLIPS}
    a=summaries["10"]
    complete=sum(r["cohort_missing_labels"]==0 for r in out)
    require((len(out),a["selected"],a["missing"],complete)==EXPECTED[h],"FROZEN_SCOPE")
    return {"horizon":h,"scheduled_windows":len(out),"complete_cohort_windows":complete,
            "training_rows":model[-2],"training_dates":model[-1],
            "slippage_bps_per_side":summaries,"window_records":out}

def run(root,supplement,key):
    parent,digest=read_local(root,"v60-allocation-research-20261202.json")
    require(digest==PARENT_SHA and parent["status"]=="V60_ALLOCATION_POLICY_RESEARCH_COMPLETE"
            and parent["keyed_feature_sha256"]==FEATURE_SHA
            and parent["approved_training_rows"]==0 and parent["model_release"]=="BLOCKED",
            "PARENT_PIN")
    calendar=load_frozen_calendar(root,supplement)
    require(calendar[-1]=="2026-11-27","CALENDAR_END")
    panel=Panel(calendar)
    proof=join_run(root,calendar,key,on_lag1=panel.receive)
    atr={i:np.frombuffer(v,dtype=np.float64).reshape(-1,WIDTH)[:,5].copy()
         for i,v in panel.groups.items()}
    days,meta=panel.finish(proof)
    require(meta["research_rows"]==TOTAL and set(atr)==set(days)
            and meta["small_cohort_excluded_rows"]==0,"PANEL_SCOPE")
    parents={r["horizon"]:r for r in parent["results"]}
    require(set(parents)=={5,20} and len(parent["results"])==2,"PARENT_HORIZONS")
    return {"status":"V68_PARTIAL_POSITION_RESEARCH_COMPLETE",**meta,
            "parent_sha256":digest,
            "results":[experiment(days,atr,calendar,h,parents[h]) for h in (5,20)],
            "raw_price_not_total_return":True,"known_only_statistics_subject_to_selection_bias":True,
            "historical_validation_previously_examined":True,"true_prospective_holdout":False,
            "no_missing_price_imputation":True,"no_replacement_or_weight_renormalization":True,
            "no_portfolio_performance_claim":True,"no_model_or_policy_selection":True,
            "historical_publication_time_verified":False,"survivorship_bias_present":True,
            "model_fit_runs":2,"fixed_research_replay_only":True,"approved_training_rows":0,
            "approved_total_return_rows":0,"model_release":"BLOCKED","trade_authorized":False,
            "http_requests":0,"production_neon_writes":0,"line_messages_sent":0}

def main():
    p=argparse.ArgumentParser(description=__doc__)
    for n in ("root","calendar-supplement","vault","output"):
        p.add_argument("--"+n,type=Path,required=True)
    a=p.parse_args()
    root,out=a.root.absolute(),a.output.absolute()
    require(out.parent==root and out.suffix==".json" and
            not any(_is_reparse(x) or not x.is_dir() or (x/".git").exists()
                    for x in (root,*root.parents)),"PRIVATE_OUTPUT_PATH")
    from scripts.twse_archive_key_vault import load_archive_key_hex
    key=load_archive_key_hex(a.vault)
    try:
        result=run(root,a.calendar_supplement.absolute(),key)
    finally:
        del key
    with out.open("x",encoding="utf-8") as f:
        json.dump(result,f,ensure_ascii=False,indent=2,allow_nan=False)
    print(json.dumps({**result,"results":[{k:v for k,v in r.items() if k!="window_records"}
                     for r in result["results"]]},indent=2,allow_nan=False))

if __name__=="__main__":
    main()
