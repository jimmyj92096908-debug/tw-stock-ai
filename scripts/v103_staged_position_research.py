"""Offline single-security staged long-position scenario, not an order engine.

Signals are caller-supplied closed-session V102 regime observations with explicit
entry geometry. Neither signal authenticity nor fillability is certified.
"""
from decimal import Decimal as D, ROUND_FLOOR, localcontext
from scripts import v95_wave_structure_research as wave
from scripts import v99_trailing_lifecycle_research as trail
from scripts import v101_relative_strength_integration as rs

ENTRY={"EARLY_BREAKOUT_CANDIDATE","CONTINUATION_BREAKOUT_CANDIDATE"}
EXIT={"STRUCTURAL_REVERSAL_RISK","BEARISH_TREND_RISK","STRUCTURE_REBUILD_REQUIRED"}
WARN={"UPTREND_DETERIORATION_WARNING","SUPPORT_BREACH_WARNING"}
REGIMES=ENTRY|EXIT|WARN|{"UPTREND_CONTINUATION_CANDIDATE","NORMAL_PULLBACK_CANDIDATE",
    "UPTREND_UNCONFIRMED","CONTRACTION_WATCH","INSUFFICIENT_TREND_EVIDENCE","MIXED_OR_UNCONFIRMED"}

def fraction(x,*,positive=False):
    if isinstance(x,bool):
        raise ValueError("FRACTION")
    try:
        n=D(str(x))
    except ArithmeticError:
        raise ValueError("FRACTION") from None
    if not n.is_finite() or not 0<=n<=1 or (positive and n==0):
        raise ValueError("FRACTION")
    return n

def whole(x):
    return max(0,int(x.to_integral_value(rounding=ROUND_FLOOR)))

def simulate(calendar,rows,signals,*,market,stock_id,start_date,end_date,
             capital,exposure_cap,risk_budget,tranches,buy_cost,sell_cost,
             slippage,policy="atr3",reduce_fraction=".5",cooldown=3):
    """All monetary settings explicit; tranche fractions of initial capital.
    Whole shares, no leverage, hypothetical proportional costs, no minimum fees.
    One pending action at a time; stops take priority at the next open.
    Unknown required fill ends replay rather than assuming execution.
    """
    with localcontext() as ctx:
        ctx.prec=34
        return _simulate(calendar,rows,signals,market,stock_id,start_date,end_date,
            capital,exposure_cap,risk_budget,tranches,buy_cost,sell_cost,slippage,
            policy,reduce_fraction,cooldown)

def _simulate(calendar,rows,signals,market,stock_id,start_date,end_date,
              capital,exposure_cap,risk_budget,tranches,buy_cost,sell_cost,slippage,
              policy,reduce_fraction,cooldown):
    rs.identity(market,stock_id)
    cal=list(map(trail.day,calendar))
    if cal!=sorted(set(cal)) or start_date not in cal or end_date not in cal or start_date>=end_date:
        raise ValueError("CALENDAR")
    si,ei=cal.index(start_date),cal.index(end_date)
    if policy not in trail.POLICIES or policy=="fixed_target":
        raise ValueError("POLICY")
    if type(cooldown) is not int or not 1<=cooldown<=120:
        raise ValueError("COOLDOWN")
    initial=wave.number(capital)
    cap=fraction(exposure_cap,positive=True)*initial
    budget=fraction(risk_budget,positive=True)*initial
    steps=[fraction(x,positive=True)*initial for x in tranches]
    bc,sc,sl=map(fraction,(buy_cost,sell_cost,slippage))
    red=fraction(reduce_fraction,positive=True)
    if not 1<=len(steps)<=5 or sum(steps)>cap or max(bc,sc,sl)>=D(".1") or red>=1:
        raise ValueError("CONFIG")
    rows=list(rows)
    bars=wave.validate(rows)
    lookup={b.day:(b,r) for b,r in zip(bars,rows,strict=True)}
    if not bars or bars[0].day>start_date or any(d not in cal or d>end_date for d in lookup):
        raise ValueError("ROW_SCOPE")
    first=cal.index(bars[0].day)
    if any(d not in lookup for d in cal[first:si+1]):
        raise ValueError("MISSING_SIGNAL_HISTORY")
    history=[lookup[d][0] for d in cal[first:si+1]]
    sig={}
    for x in signals:
        d=trail.day(x["as_of"])
        if (x["market"],x["stock_id"])!=(market,stock_id) or d not in cal[si:ei+1] or d in sig or x["regime"] not in REGIMES:
            raise ValueError("SIGNAL_SCOPE")
        if x["regime"] in ENTRY:
            stop=wave.number(x["structural_stop"])
            limit=wave.number(x["entry_cap"])
            if stop>=limit or (d in lookup and stop>=lookup[d][0].close):
                raise ValueError("SIGNAL_GEOMETRY")
        sig[d]=x
    cash=initial; qty=0; cost=D(0); realized=D(0); total_cost=D(0)
    stop=peak=last_buy=None
    stage=0; reduced=False; campaign=0; last_exit=None; entry_index=None
    pending=None; events=[]; sessions=[]
    def result(status,unknown=None):
        mark=history[-1].close if history else None
        nav=None if unknown else cash+qty*mark
        return {"market":market,"stock_id":stock_id,"status":status,"unknown_date":unknown,
                "events":events,"sessions":sessions,"campaigns":campaign,"shares":qty,
                "cash":str(cash),"remaining_cost_basis":str(cost),"realized_net_pnl":str(realized),
                "modeled_costs":str(total_cost),"ending_marked_nav":None if nav is None else str(nav),
                "marked_net_return":None if nav is None else str(nav/initial-1),
                "open_marks_exclude_future_exit_costs":True,
                "open_position_censored":qty>0,"signal_on_final_day_unexecuted":pending is not None,
                "policy":policy,"risk_budget_is_modeled_not_loss_guarantee":True,
                "signal_authenticity_verified":False,"fillability_is_assumed_not_verified":True,
                "corporate_actions_verified":False,"historical_availability_verified":False,
                "whole_shares_not_exchange_lot_certification":True,
                "proportional_cost_scenario_only":True,"research_only":True,
                "approved_training_rows":0,"trade_authorized":False,"model_release":"BLOCKED"}
    def sell(n,raw,d,reason):
        nonlocal qty,cash,cost,realized,total_cost,last_exit,pending
        price=raw*(1-sl)
        proceeds=n*price*(1-sc)
        allocated=cost if n==qty else cost*n/qty
        cash+=proceeds; qty-=n; cost-=allocated; realized+=proceeds-allocated
        total_cost+=n*(raw-price)+n*price*sc
        events.append({"date":d,"action":reason,"shares":n,"raw_price":str(raw),"net_cash":str(proceeds)})
        if qty==0:
            last_exit=cal.index(d); pending=None
    def queue(d,i):
        x=sig.get(d)
        if x is None:
            return None
        state=x["regime"]
        if qty:
            if state in EXIT:
                return ("EXIT",d,x)
            if state in WARN and not reduced and qty>1:
                return ("REDUCE",d,x)
            if state=="CONTINUATION_BREAKOUT_CANDIDATE" and stage<len(steps) and not reduced and history[-1].close>last_buy and qty*history[-1].close*(1-sl)*(1-sc)>cost:
                return ("ADD",d,x)
        elif state in ENTRY and (last_exit is None or i-last_exit>=cooldown):
            return ("ENTRY",d,x)
        return None
    pending=queue(start_date,si)
    for i in range(si+1,ei+1):
        d=cal[i]
        if d not in lookup:
            return result("UNKNOWN_MISSING_SESSION",d)
        b,row=lookup[d]
        fill=row.get("assumed_fillable",False)
        if type(fill) is not bool:
            raise ValueError("FILL_ASSUMPTION")
        buy_fill=row.get("assumed_buy_fillable",fill)
        sell_fill=row.get("assumed_sell_fillable",fill)
        new_risk=row.get("new_risk_permitted",True)
        if any(type(x) is not bool for x in (buy_fill,sell_fill,new_risk)):
            raise ValueError("SIDE_FILL_ASSUMPTION")
        # Side-specific evidence may restrict but never override a false base assumption.
        buy_fill=fill and buy_fill
        sell_fill=fill and sell_fill
        action=pending; pending=None
        active=stop if qty else None
        # Existing stop at opening precedes any scheduled transaction.
        if qty and b.open<=stop:
            if not sell_fill:
                return result("UNKNOWN_STOP_FILL",d)
            sell(qty,b.open,d,"STOP_OPEN_GAP")
            action=None
        if action is not None:
            kind,sd,x=action
            if kind in ("EXIT","REDUCE") and qty:
                n=qty if kind=="EXIT" else max(1,whole(D(qty)*red))
                if not sell_fill:
                    return result("UNKNOWN_SCHEDULED_SELL_FILL",d)
                sell(n,b.open,d,kind)
                reduced=kind=="REDUCE"
            elif kind in ("ENTRY","ADD") and (qty==0)==(kind=="ENTRY"):
                if not new_risk:
                    events.append({"date":d,"signal_date":sd,"action":kind+"_BLOCKED_PREOPEN_RISK"})
                else:
                    proposed=wave.number(x["structural_stop"])
                    limit=wave.number(x["entry_cap"])
                    # Add cannot lower the existing stop or average down.
                    effective=proposed if kind=="ENTRY" else max(stop,proposed)
                    paid=b.open*(1+sl)*(1+bc)
                    if effective<b.open and paid<=limit and (kind=="ENTRY" or (b.open>last_buy and qty*b.open*(1-sl)*(1-sc)>cost)):
                        liquidation=effective*(1-sl)*(1-sc)
                        existing_risk=qty*max(D(0),b.open-liquidation)
                        unit_risk=paid-liquidation
                        n=min(whole(cash/paid),whole((cap-qty*b.open)/paid),
                              whole((budget-existing_risk)/unit_risk),
                              whole(steps[0 if kind=="ENTRY" else stage]/paid))
                        if n:
                            if not buy_fill:
                                return result("UNKNOWN_BUY_FILL",d)
                            if kind=="ENTRY":
                                campaign+=1; stage=0; reduced=False; peak=b.open
                                entry_index=len(history)
                            # The structural stop was supplied on the prior close.
                            # An accepted ADD may ratchet it at this open only.
                            stop=effective
                            cash-=n*paid; cost+=n*paid; qty+=n; stage+=1; last_buy=b.open
                            total_cost+=n*(paid-b.open)
                            events.append({"date":d,"signal_date":sd,"action":kind,"shares":n,
                                           "raw_price":str(b.open),"net_cash":str(-n*paid),"stop":str(stop)})
                        else:
                            events.append({"date":d,"signal_date":sd,"action":kind+"_REJECTED_BUDGET"})
                    else:
                        events.append({"date":d,"signal_date":sd,"action":kind+"_REJECTED_OPEN"})
        if qty and b.low<=stop:
            if not sell_fill:
                return result("UNKNOWN_STOP_FILL",d)
            sell(qty,stop,d,"STOP_TOUCH")
        history.append(b)
        if qty:
            peak=max(peak,b.high)
            p=trail.candidate(policy,history,peak,entry_index)
            if p is not None:
                stop=max(stop,p)
        else:
            stop=peak=last_buy=None
        pending=queue(d,i)
        sessions.append({"date":d,"shares":qty,"cash":str(cash),"nav":str(cash+qty*b.close),
                         "active_stop_before_open":None if active is None else str(active),
                         "next_stop":None if stop is None else str(stop),
                         "next_action":None if pending is None else pending[0]})
    return result("OPEN_CENSORED" if qty else "FLAT_AT_END")
