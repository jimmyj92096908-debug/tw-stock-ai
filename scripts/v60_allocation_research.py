"""V6 first allocation study: fixed horizon, cost scenarios, validation-only policy selection."""
import argparse
import json
import math
from pathlib import Path
import numpy as np
from scripts.v51_expanded_chip_fixed_research import Panel,TOTAL
from scripts.v51_expanded_chip_join import run as join_run
from scripts.v51_daily_chip_research import fit,WIDTH
from scripts.v51_probability_calibration import schedule,scores
from scripts.v51_adaptive_ridge_research import net,FEE,TAX
from scripts.v51_mops_risk_audit import sequence_metrics
from scripts.v51_issuer_depth import load_frozen_calendar
from scripts.v51_issuer_3416_cash_capture import write_json
from scripts.v51_continuation_seed import _is_reparse

CAP=.10
ATR_FLOOR=.005
SLIPS=(0,10,25,50)
POLICIES={"cash":("equal",0.)}
for method in ("equal","inverse_atr"):
    for pct in (25,50,75,100):
        POLICIES[f"{method}_{pct}"]=(method,pct/100)

def sleeve(atr,method):
    atr=np.asarray(atr,float)
    if atr.ndim!=1 or len(atr)<10 or not np.isfinite(atr).all() or np.any(atr<0) or method not in ("equal","inverse_atr"):
        raise ValueError("ALLOC_INPUT")
    raw=np.ones(len(atr)) if method=="equal" else 1/np.maximum(atr,ATR_FLOOR)
    out=np.zeros(len(atr))
    active=np.ones(len(atr),dtype=bool)
    remaining=1.
    while active.any():
        x=remaining*raw[active]/raw[active].sum()
        hit=x>CAP
        if not hit.any():
            out[active]=x
            break
        idx=np.flatnonzero(active)[hit]
        out[idx]=CAP
        active[idx]=False
        remaining=1-float(out.sum())
    if not np.isclose(out.sum(),1,rtol=0,atol=1e-10) or np.any(out<0) or np.any(out>CAP+1e-12):
        raise ValueError("ALLOC_CAP")
    return out

def portfolio_return(gross,weights,exposure,slippage):
    y,w=np.asarray(gross,float),np.asarray(weights,float)
    if (y.ndim!=1 or w.shape!=y.shape or not len(y) or not np.isfinite(w).all()
        or np.any(w<0) or not np.isclose(w.sum(),1,rtol=0,atol=1e-10)
        or exposure not in (0.,.25,.5,.75,1.) or slippage not in SLIPS):
        raise ValueError("ALLOC_RETURN_INPUT")
    if np.any(np.isinf(y)) or np.any(y[np.isfinite(y)]<=-1):
        raise ValueError("ALLOC_GROSS_RETURN")
    if not np.isfinite(y).all():
        return None
    if exposure==0:
        return 0.
    return float(exposure*np.dot(w,net(y,slippage)))

def window(a,atr,p,h,i,calendar):
    y=a[:,15+(5,20).index(h)]
    if p.shape!=y.shape or atr.shape!=y.shape or not np.isfinite(p).all() or not np.isfinite(atr).all() or np.any(atr<0):
        raise ValueError("ALLOC_WINDOW")
    selected=np.argsort(-p,kind="stable")[:math.ceil(len(y)*.2)]
    eq=sleeve(atr[selected],"equal")
    inv=sleeve(atr[selected],"inverse_atr")
    missing=int((~np.isfinite(y)).sum())
    r={"signal_date":calendar[i],"exit_date":calendar[i+h],"cohort_rows":len(y),
       "selected_rows":len(selected),"missing_labels":missing,
       "selected_missing_labels":int((~np.isfinite(y[selected])).sum()),
       "max_inverse_atr_sleeve_weight":float(inv.max()),"results":{}}
    # Every policy and benchmark shares exactly the same complete-cohort windows.
    if missing:
        return r
    if np.any(y<=-1):
        raise ValueError("ALLOC_LABEL")
    for slip in SLIPS:
        selected_net=net(y[selected],slip)
        gains=selected_net[selected_net>0]
        losses=selected_net[selected_net<0]
        r["results"][str(slip)]={"benchmark":float(net(y,slip).mean()),
            "selected_trades":len(selected),"selected_positive":int(len(gains)),
            "selected_gain_sum":float(gains.sum()),"selected_loss_abs_sum":float(-losses.sum()),
            "policies":{k:portfolio_return(y[selected],eq if method=="equal" else inv,exp,slip)
                        for k,(method,exp) in POLICIES.items()}}
    return r

def select(rows):
    complete=[r for r in rows if r["results"]]
    if len(complete)<5 or 2*len(complete)<len(rows):
        return None,{}
    objectives={}
    for k in POLICIES:
        x=np.array([r["results"]["10"]["policies"][k] for r in complete])
        # Predeclared downside penalty. Cash is a valid no-risk alternative.
        objectives[k]=float(x.mean()-.5*np.maximum(-x,0).mean())
    winner=max(POLICIES,key=lambda k:(objectives[k],-POLICIES[k][1],POLICIES[k][0]=="equal"))
    return winner,objectives

def report(rows,winner):
    complete=[r for r in rows if r["results"]]
    result={}
    for slip in SLIPS:
        records=[r["results"][str(slip)] for r in complete]
        benchmark=[r["benchmark"] for r in records]
        policies={}
        for k,(_,exp) in POLICIES.items():
            x=[r["policies"][k] for r in records]
            m=sequence_metrics(x)
            m["mean_net_excess_vs_same_cohort"]=float(np.mean(np.subtract(x,benchmark))) if x else None
            m["active_investment_windows"]=len(x) if exp else 0
            if not exp:
                m["win_rate"]=None
            policies[k]=m
        n=sum(r["selected_trades"] for r in records)
        pos=sum(r["selected_positive"] for r in records)
        g=sum(r["selected_gain_sum"] for r in records)
        l=sum(r["selected_loss_abs_sum"] for r in records)
        result[str(slip)]={"same_cohort_equal_weight_benchmark":sequence_metrics(benchmark),
            "policies":policies,
            "selected_position_net_win_fraction":pos/n if n else None,
            "selected_position_count":n,"selected_positive_count":pos,
            "selected_unweighted_profit_factor":g/l if l>0 else None}
    return {"scheduled_windows":len(rows),"complete_windows":len(complete),
        "missing_windows":len(rows)-len(complete),"missing_labels":sum(r["missing_labels"] for r in rows),
        "full_scheduled_coverage":bool(rows) and len(complete)==len(rows),
        "selected_validation_policy":winner,"slippage_bps_per_side":result}

def experiment(days,atr,calendar,h):
    start=next(i for i,d in enumerate(calendar) if d.startswith("2025"))
    split=next(i for i,d in enumerate(calendar) if d.startswith("2026"))
    cols=list(range(15))
    model=fit(days,start,h,cols)
    def windows(first,end):
        return [window(days[i],atr[i],scores(model,days[i],cols),h,i,calendar)
                for i in schedule(days,first,end,h)]
    validation=windows(start,split)
    winner,obj=select(validation)
    diagnostic=windows(split,len(calendar))
    return {"horizon":h,"training_rows":model[-2],"training_dates":model[-1],
        "validation_policy":winner,"validation_objectives":obj,
        "validation":report(validation,winner),"diagnostic":report(diagnostic,winner),
        "validation_window_records":validation,"diagnostic_window_records":diagnostic}

def run(root,calendar,key):
    panel=Panel(calendar)
    proof=join_run(root,calendar,key,on_lag1=panel.receive)
    # Copy the raw adjusted-price ATR fraction before in-place cross-sectional ranking.
    atr={i:np.frombuffer(v,dtype=np.float64).reshape(-1,WIDTH)[:,5].copy() for i,v in panel.groups.items()}
    days,meta=panel.finish(proof)
    if meta["research_rows"]!=TOTAL or meta["small_cohort_excluded_rows"]!=0 or set(atr)!=set(days):
        raise ValueError("ALLOC_PANEL")
    return {"status":"V60_ALLOCATION_POLICY_RESEARCH_COMPLETE",**meta,
        "results":[experiment(days,atr,calendar,h) for h in (5,20)],
        "policies":{k:{"method":m,"equity_exposure":e} for k,(m,e) in POLICIES.items()},
        "max_single_stock_fraction_of_equity_sleeve":CAP,"atr_fraction_floor":ATR_FLOOR,
        "selection_objective":"2025 equal-window mean net return minus half mean downside, 10 bps per side",
        "selection_fraction":.2,"fee_bps_per_side":FEE,"sell_tax_bps":TAX,
        "cash_return_assumed_zero":True,"training_before_2025":True,"validation_year":2025,"diagnostic_year":2026,
        "historical_test_previously_examined":True,"true_prospective_holdout":False,
        "missing_full_cohort_windows_excluded_and_counted":True,"no_replacement_of_missing_positions":True,
        "selected_position_win_rate_not_independent_trade_evidence":True,
        "raw_price_returns_not_total_return":True,"drawdown_at_window_boundaries_only":True,
        "no_daily_nav_or_annualized_sharpe":True,"no_actual_fill_or_lot_size_verification":True,
        "historical_publication_time_verified":False,"survivorship_bias_present":True,
        "model_fit_runs":2,"production_neon_writes":0,"http_requests":0,"line_messages_sent":0,
        "new_predictions_issued":0,"approved_training_rows":0,"model_release":"BLOCKED","trade_authorized":False}

def main():
    p=argparse.ArgumentParser(description=__doc__)
    for n in ("root","calendar-supplement","vault","output"):
        p.add_argument("--"+n,type=Path,required=True)
    a=p.parse_args()
    if (a.output.parent.resolve()!=a.root.resolve() or a.output.suffix!=".json" or a.output.exists()
        or a.output.is_symlink() or any(_is_reparse(x) for x in (a.root,*a.root.parents))):
        raise ValueError("ALLOC_OUTPUT")
    calendar=load_frozen_calendar(a.root,a.calendar_supplement)
    if calendar[-1]!="2026-11-27":
        raise ValueError("ALLOC_REFERENCE")
    from scripts.twse_archive_key_vault import load_archive_key_hex
    key=load_archive_key_hex(a.vault)
    try:
        r=run(a.root,calendar,key)
    finally:
        del key
    write_json(a.output,r)
    print(json.dumps({**r,"results":[{k:v for k,v in x.items() if not k.endswith("_window_records")} for x in r["results"]]},indent=2,allow_nan=False))

if __name__=="__main__":
    main()
