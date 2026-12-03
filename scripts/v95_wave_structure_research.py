"""Confirmed swing structure and theoretical equal-move projections.
Pure prefix-only research. No orders, data retrieval, or fitted model.
"""
from dataclasses import dataclass
from datetime import date
from decimal import Decimal, InvalidOperation, localcontext

@dataclass(frozen=True)
class Bar:
    day: str
    open: Decimal
    high: Decimal
    low: Decimal
    close: Decimal

@dataclass(frozen=True)
class Pivot:
    kind: str
    index: int
    confirmed_index: int
    price: Decimal

def number(x):
    try:
        if isinstance(x,bool):
            raise ValueError("PRICE")
        v=Decimal(str(x))
        if not v.is_finite() or v<=0 or v>Decimal("1e12") or v<Decimal("1e-12"):
            raise ValueError("PRICE")
        return v
    except (InvalidOperation,TypeError):
        raise ValueError("PRICE") from None

def validate(rows):
    bars=[]
    for r in rows:
        d=r["date"]
        if not isinstance(d,str) or date.fromisoformat(d).isoformat()!=d or (bars and d<=bars[-1].day):
            raise ValueError("DATE_ORDER")
        o,h,l,c=(number(r[k]) for k in ("open","high","low","close"))
        if not l<=min(o,c)<=max(o,c)<=h:
            raise ValueError("OHLC")
        bars.append(Bar(d,o,h,l,c))
    return bars

def pivots(bars,left=3,right=3):
    if type(left) is not int or type(right) is not int or not 1<=left<=30 or not 1<=right<=30:
        raise ValueError("PIVOT_WINDOW")
    out=[]
    for i in range(left,len(bars)-right):
        b=bars[i]
        other=bars[i-left:i]+bars[i+1:i+right+1]
        high=all(b.high>x.high for x in other)
        low=all(b.low<x.low for x in other)
        if high==low:
            continue
        p=Pivot("high" if high else "low",i,i+right,b.high if high else b.low)
        if out and out[-1].kind==p.kind:
            old=out[-1]
            if (p.kind=="high" and p.price>old.price) or (p.kind=="low" and p.price<old.price):
                out[-1]=p
        else:
            out.append(p)
    return out

def targets(low,high,breakout):
    l,h,b=map(number,(low,high,breakout))
    if h<=l:
        raise ValueError("SWING_RANGE")
    with localcontext() as ctx:
        ctx.prec=34
        a=b+(h-l)
        r=b*h/l
    return {"equal_price":str(a),"equal_ratio":str(r)}

def describe(p,bars):
    return {"kind":p.kind,"date":bars[p.index].day,
            "confirmed_on":bars[p.confirmed_index].day,"price":str(p.price)}

def analyze(rows,*,left=3,right=3,price_basis="raw"):
    if price_basis not in ("raw","reference_adjusted_research"):
        raise ValueError("PRICE_BASIS")
    bars=validate(rows)
    ps=pivots(bars,left,right)
    result={"as_of":bars[-1].day if bars else None,"price_basis":price_basis,
            "status":"NO_CONFIRMED_SETUP","pivots":[describe(p,bars) for p in ps],
            "calendar_continuity_verified":False,"corporate_actions_verified":False,
            "historical_availability_verified":False,"research_only":True,
            "trade_authorized":False,"model_release":"BLOCKED"}
    if len(ps)<3:
        return result
    l,h,p=ps[-3:]
    if (l.kind,h.kind,p.kind)!=("low","high","low") or not l.price<p.price<h.price:
        return result
    result.update(neckline=str(h.price),invalidation_low=str(p.price),
                  observed_close=str(bars[-1].close),prior_low=describe(l,bars),
                  prior_high=describe(h,bars),pullback_low=describe(p,bars))
    earlier=any(b.close>h.price for b in bars[h.index+1:-1])
    breached=any(b.low<p.price for b in bars[p.index+1:])
    if breached:
        result["status"]="INVALIDATED"
    elif earlier:
        result["status"]="ALREADY_BROKEN"
    elif bars[-1].close>h.price:
        result["status"]="BREAKOUT_CANDIDATE"
        result["theoretical_targets"]=targets(l.price,h.price,h.price)
    else:
        result["status"]="WAITING_BREAKOUT"
        result["conditional_targets"]=targets(l.price,h.price,h.price)
    return result
