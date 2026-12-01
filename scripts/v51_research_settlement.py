"""20-session raw-price research settlement arithmetic, not execution or total return.

Caller must supply an authenticated score archive and separately admitted dated
outcomes. This module does not fetch prices or certify a trading calendar.
"""
from collections import Counter
from datetime import date
import math
import re
from scripts.v51_mops_candidate_freeze import NAMES,HORIZON
from scripts.v51_mops_daily_score import digest
from scripts.v51_adaptive_ridge_research import net

SLIPPAGE=(0,10,25,50)

def iso(d):
    if not isinstance(d,str) or date.fromisoformat(d).isoformat()!=d:
        raise ValueError("SETTLEMENT_DATE")
    return d

def horizon_window(calendar,signal,as_of):
    iso(signal)
    iso(as_of)
    if (not isinstance(calendar,list) or len(calendar)>5000
        or calendar!=sorted(set(calendar)) or signal not in calendar
        or any(iso(d)>as_of or date.fromisoformat(d).weekday()>=5 for d in calendar)):
        raise ValueError("SETTLEMENT_CALENDAR")
    i=calendar.index(signal)
    if len(calendar)-i-1<HORIZON:
        return None
    return calendar[i+1:i+HORIZON+1]

def identity(m,s):
    if m not in ("twse","tpex") or not isinstance(s,str) or not re.fullmatch(r"[0-9]{4}",s) or s in ("1589","1808"):
        raise ValueError("SETTLEMENT_IDENTITY")
    return m,s

def selections(scores):
    if not isinstance(scores,dict) or set(scores)!=set(NAMES):
        raise ValueError("SETTLEMENT_MODELS")
    cohort=None
    selected={}
    for name in NAMES:
        rows=scores[name]
        if not isinstance(rows,list) or not 10<=len(rows)<=5000:
            raise ValueError("SETTLEMENT_SCORE_COUNT")
        keys=[]
        previous=None
        n=math.ceil(len(rows)*.2)
        for i,r in enumerate(rows):
            k=identity(r["market"],r["stock_id"])
            v=r["research_score"]
            if (type(r["rank"]) is not int or r["rank"]!=i+1 or type(v) not in (int,float)
                or not math.isfinite(v) or r["top20pct"] is not (i<n)
                or (previous is not None and (-v,k)<previous)):
                raise ValueError("SETTLEMENT_SCORE_ORDER")
            previous=(-v,k)
            keys.append(k)
        current=set(keys)
        if (len(current)!=len(keys) or len({s for m,s in keys})!=len(keys)
            or {m for m,s in keys}!={"twse","tpex"} or (cohort is not None and current!=cohort)):
            raise ValueError("SETTLEMENT_SCORE_COHORT")
        cohort=current
        selected[name]=keys[:n]
    return sorted(cohort),selected

def outcomes(cohort,window,rows,affected):
    allowed=set(cohort)
    dates=set(window)
    by={}
    for row in rows:
        if len(row)!=6:
            raise ValueError("SETTLEMENT_PRICE_ROW")
        m,s,d,o,c,v=row
        k=identity(m,s)
        if k not in allowed or d not in dates or (k,d) in by:
            raise ValueError("SETTLEMENT_PRICE_KEY")
        if any(type(x) not in (int,float) or not math.isfinite(x) or x<=0 for x in (o,c,v)):
            raise ValueError("SETTLEMENT_PRICE_VALUE")
        by[k,d]=(o,c,v)
    if not set(affected)<=allowed:
        raise ValueError("SETTLEMENT_ACTION_KEY")
    result={}
    reasons=Counter()
    for k in cohort:
        if k in affected:
            reasons["observed_action_quarantined"]+=1
        elif any((k,d) not in by for d in window):
            reasons["incomplete_holding_path"]+=1
        else:
            g=by[k,window[-1]][1]/by[k,window[0]][0]-1
            if not math.isfinite(g) or g<=-1:
                raise ValueError("SETTLEMENT_RETURN")
            result[k]=g
    return result,dict(reasons)

def portfolio(keys,returns):
    missing=sum(k not in returns for k in keys)
    g=None if missing else math.fsum(returns[k] for k in keys)/len(keys)
    return {"positions":len(keys),"missing_paths":missing,"raw_price_gross":g,
            "net_by_slippage_bps_per_side":{str(b):None if g is None else net(g,b) for b in SLIPPAGE}}

def settle(scores,calendar,signal,as_of,rows,affected=()):
    cohort,selected=selections(scores)
    window=horizon_window(calendar,signal,as_of)
    report={"status":"RESEARCH_WINDOW_NOT_MATURE","signal_date":signal,"as_of":as_of,
            "horizon_sessions":HORIZON,"score_sha256":digest(scores),"cohort_rows":len(cohort),
            "research_only":True,"trade_authorized":False,"model_release":"BLOCKED",
            "calendar_independently_verified":False,"price_source_independently_verified":False,
            "corporate_action_coverage_verified":False,"approved_total_return":False,
            "counts_as_forward_evaluation":False,"actual_execution_verified":False,
            "benchmark_type":"equal_weight_original_score_cohort","selection_fraction":.2,
            "primary_slippage_bps_per_side":10,"production_neon_writes":0,"line_messages_sent":0}
    if window is None:
        if rows or affected:
            raise ValueError("SETTLEMENT_PREMATURE_OUTCOME")
        return report
    affected=set(affected)
    returns,reasons=outcomes(cohort,window,rows,affected)
    benchmark=portfolio(cohort,returns)
    models={}
    for name,keys in selected.items():
        p=portfolio(keys,returns)
        p["net_excess_by_slippage_bps_per_side"]={
            b:None if v is None or benchmark["net_by_slippage_bps_per_side"][b] is None
            else v-benchmark["net_by_slippage_bps_per_side"][b]
            for b,v in p["net_by_slippage_bps_per_side"].items()}
        models[name]=p
    report.update(status="RAW_PRICE_RESEARCH_WINDOW_COMPLETE" if len(returns)==len(cohort) else "RAW_PRICE_RESEARCH_WINDOW_PARTIAL",
                  entry_date=window[0],exit_date=window[-1],window_sha256=digest(window),
                  complete_paths=len(returns),missing_paths=len(cohort)-len(returns),
                  missing_reasons=reasons,benchmark=benchmark,models=models,
                  daily_drawdown_or_annualized_sharpe_available=False)
    return report
