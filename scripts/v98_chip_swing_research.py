"""Lagged chip diagnostics for swing research; no trade or training admission.

Caller supplies one stock's V93-style factor observations. Exact source-date
checks prevent stale carry-forward, not retrospective publication certification.
"""
from datetime import date
from decimal import Decimal, InvalidOperation

D=Decimal
FIELDS=("foreign_net20_over_volume20_lag1","trust_net20_over_volume20_lag1",
        "dealer_net20_over_volume20_lag1","margin_balance_change_over_previous",
        "short_balance_change_over_previous","sbl_sale_balance_daily_change")

def day(x):
    if not isinstance(x,str) or date.fromisoformat(x).isoformat()!=x:
        raise ValueError("DATE")
    return x

def numeric(x,change=False):
    if x is None:
        return None
    if isinstance(x,bool):
        raise ValueError("FACTOR")
    try:
        n=D(str(x))
    except (InvalidOperation,TypeError):
        raise ValueError("FACTOR") from None
    if not n.is_finite() or abs(n)>D("1e12") or (change and n< -1):
        raise ValueError("FACTOR")
    return n

def observation(row,signal,source,market,stock):
    if row is None:
        return dict.fromkeys(FIELDS)
    if (row.get("market"),row.get("stock_id"),row.get("signal_date"),
            row.get("source_date"))!=(market,stock,signal,source):
        raise ValueError("OBSERVATION_IDENTITY_OR_LAG")
    return {k:numeric(row.get(k),i>=3) for i,k in enumerate(FIELDS)}

def both(a,b,sign):
    if a is None or b is None:
        return None
    return a*sign>0 and b*sign>0

def analyze(calendar,signal_date,market,stock_id,current,previous=None):
    """Current and optional immediately preceding signal-date snapshots.

    Thresholds are frozen initial hypotheses, not calibrated indicators.
    Institutional figures are 20-session normalized flows, not daily buying.
    Credit and lending changes use the preceding source session.
    """
    cal=list(map(day,calendar))
    day(signal_date)
    if cal!=sorted(set(cal)) or signal_date not in cal:
        raise ValueError("CALENDAR")
    if market not in ("twse","tpex") or not isinstance(stock_id,str) or not stock_id.isascii() or not stock_id.isdigit() or not 4<=len(stock_id)<=6 or stock_id in ("1589","1808"):
        raise ValueError("STOCK_SCOPE")
    i=cal.index(signal_date)
    if i<1 or (previous is not None and i<2):
        raise ValueError("LAG_HISTORY")
    c=observation(current,signal_date,cal[i-1],market,stock_id)
    p=observation(previous,cal[i-1],cal[i-2],market,stock_id) if previous is not None else dict.fromkeys(FIELDS)
    f,t,d,m,short,sbl=(c[k] for k in FIELDS)
    pf,pt=(p[k] for k in FIELDS[:2])
    buying=both(f,t,1)
    selling=both(f,t,-1)
    prior_buy=both(pf,pt,1)
    prior_sell=both(pf,pt,-1)
    reversal=None if buying is None or prior_sell is None else buying and prior_sell
    weakening=None if selling is None or prior_buy is None else selling and prior_buy
    surge=None if m is None else m>=D(".10")
    leverage=None if selling is None or surge is None else selling and surge
    lending=None if sbl is None else sbl>=D(".10")
    margin_short=None if short is None else short>=D(".10")
    support=None if buying is None or m is None else buying and m<=0
    flags={"foreign_trust_positive20":buying,"foreign_trust_negative20":selling,
           "joint_negative_to_positive20":reversal,"joint_positive_to_negative20":weakening,
           "margin_balance_surge":surge,"selling_with_margin_surge":leverage,
           "lending_balance_surge":lending,"margin_short_balance_surge":margin_short,
           "positive_flow_nonincreasing_margin":support}
    warnings=[k for k in ("joint_positive_to_negative20","selling_with_margin_surge",
                         "lending_balance_surge","margin_short_balance_surge") if flags[k] is True]
    missing=[k for k,x in c.items() if x is None]
    if warnings:
        status="CHIP_RISK_WARNING"
    elif missing:
        status="INSUFFICIENT_CORE_CHIP_EVIDENCE"
    elif support:
        status="CHIP_SUPPORT_CANDIDATE"
    else:
        status="CHIP_MIXED"
    return {"market":market,"stock_id":stock_id,"signal_date":signal_date,
            "required_source_date":cal[i-1],"status":status,"flags":flags,
            "warnings":warnings,"missing_core_fields":missing,
            "core_values":{k:None if x is None else str(x) for k,x in c.items()},
            "previous_signal_supplied":previous is not None,
            "full_chip_dimension_complete":False,"daytrade_ratio":None,
            "tdcc_ownership_change":None,
            "daytrade_and_tdcc_status":"NOT_INTEGRATED",
            "historical_availability_verified":False,"source_authentication_verified":False,
            "calendar_continuity_verified":False,"historical_roster_verified":False,
            "research_only":True,"trade_authorized":False,"model_release":"BLOCKED"}
