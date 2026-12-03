"""Causal daily trend and hypothetical entry geometry; no execution."""
from decimal import Decimal, localcontext
from scripts import v95_wave_structure_research as wave
from scripts import v96_volume_breakout_research as vol

D=Decimal

def enc(v):
    return None if v is None else str(v)

def sma(bars,n):
    return sum(b.close for b in bars[-n:])/n if len(bars)>=n else None

def atr(bars,n=14):
    if len(bars)<n+1:
        return None
    return sum(max(bars[i].high-bars[i].low,
                   abs(bars[i].high-bars[i-1].close),
                   abs(bars[i].low-bars[i-1].close))
               for i in range(len(bars)-n,len(bars)))/n

def gaps(bars,lookback=60):
    """Unfilled remnants of full-range gaps; current closed bar included."""
    found=[]
    for i in range(max(1,len(bars)-lookback),len(bars)):
        a,b=bars[i-1],bars[i]
        tail=bars[i+1:]
        if b.low>a.high:
            lo=a.high
            hi=min([b.low]+[x.low for x in tail])
            kind="up"
        elif b.high<a.low:
            lo=max([b.high]+[x.high for x in tail])
            hi=a.low
            kind="down"
        else:
            continue
        if lo<hi:
            found.append({"date":b.day,"kind":kind,"lower":str(lo),"upper":str(hi)})
    return found

def entry_geometry(stop,target,min_rr=2):
    s,t,r=map(wave.number,(stop,target,min_rr))
    if t<=s:
        raise ValueError("ENTRY_GEOMETRY")
    return (t+r*s)/(1+r)

def analyze(rows,*,left=3,right=3,price_basis="raw"):
    rows=list(rows)
    bars=wave.validate(rows)
    volumes=[vol.volume(r.get("volume")) for r in rows]
    setup=wave.analyze(rows,left=left,right=right,price_basis=price_basis)
    result={"as_of":setup["as_of"],"wave_status":setup["status"],
            "status":"INSUFFICIENT_TREND_HISTORY","research_only":True,
            "historical_availability_verified":False,"calendar_continuity_verified":False,
            "corporate_actions_verified":False,"trade_authorized":False,
            "model_release":"BLOCKED","price_basis":price_basis}
    if not bars:
        return result
    with localcontext() as ctx:
        ctx.prec=34
        c=bars[-1].close
        ma={n:sma(bars,n) for n in (5,20,60)}
        old={n:sma(bars[:-5],n) for n in ma}
        slopes={n:None if old[n] is None else ma[n]/old[n]-1 for n in ma}
        deviation={n:None if ma[n] is None else c/ma[n]-1 for n in ma}
        a=atr(bars)
        levels=[]
        def level(kind,p,d):
            if p is not None:
                levels.append({"kind":kind,"price":str(p),"date":d,
                    "side":"below" if p<c else "above" if p>c else "at_price"})
        for n,p in ma.items():
            level("MA"+str(n),p,bars[-1].day)
        for p in wave.pivots(bars,left,right)[-8:]:
            level("confirmed_"+p.kind,p.price,bars[p.index].day)
        g=gaps(bars)
        for x in g:
            level("gap_"+x["kind"]+"_lower",D(x["lower"]),x["date"])
            level("gap_"+x["kind"]+"_upper",D(x["upper"]),x["date"])
        high_volume=[]
        for i in range(max(20,len(bars)-60),len(bars)):
            ratio=vol.ratio(volumes[i],vol.mean(volumes[i-20:i]))
            if ratio is not None and ratio>=2:
                high_volume.append(bars[i].day)
                level("high_volume_low",bars[i].low,bars[i].day)
                level("high_volume_high",bars[i].high,bars[i].day)
        above=[D(x["price"]) for x in levels if x["side"]=="above"]
        below=[D(x["price"]) for x in levels if x["side"]=="below"]
        result.update(close=str(c),ma={str(n):enc(v) for n,v in ma.items()},
                      slope_5_sessions={str(n):enc(v) for n,v in slopes.items()},
                      deviation={str(n):enc(v) for n,v in deviation.items()},
                      atr14_simple=enc(a),levels=levels,unfilled_gaps=g,
                      high_volume_dates=high_volume,
                      nearest_reference_below=enc(max(below) if below else None),
                      nearest_reference_above=enc(min(above) if above else None),
                      ma5_overextended=None if deviation[5] is None else deviation[5]>D(".15"),
                      ma60_falling_overhead=None if slopes[60] is None else slopes[60]<0 and c<ma[60],
                      volume_evidence=vol.evidence(rows,left=left,right=right,price_basis=price_basis))
        if any(v is None for v in slopes.values()) or a is None or a<=0:
            return result
        result["trend"]="BULLISH_ALIGNMENT" if c>=ma[5]>ma[20]>ma[60] and slopes[20]>0 and slopes[60]>0 else "MIXED_OR_WEAK"
        result["status"]="NO_ENTRY_GEOMETRY"
        if setup["status"] not in ("WAITING_BREAKOUT","BREAKOUT_CANDIDATE"):
            return result
        stop=D(setup["invalidation_low"])
        neckline=D(setup["neckline"])
        targets=setup.get("theoretical_targets",setup.get("conditional_targets"))
        target=min(map(D,targets.values()))
        # Two separate theoretical zones, not executable prices.
        # Both use lower equal-move projection and an initial gross 2:1 ratio.
        cap=entry_geometry(stop,target)
        pullback_lo=stop+a*D(".25")
        pullback_hi=min(stop+a,cap,neckline)
        break_hi=min(neckline+a,cap,ma[5]*D("1.15"))
        result.update(structural_stop=str(stop),neckline=str(neckline),
                      lower_theoretical_target=str(target),min_gross_reward_risk="2",
                      reward_risk_entry_cap=str(cap),breakout_chase_cap=str(break_hi),
                      pullback_zone=[str(pullback_lo),str(pullback_hi)] if pullback_lo<=pullback_hi else None,
                      breakout_zone=[str(neckline),str(break_hi)] if neckline<break_hi else None,
                      observed_gross_reward_risk=enc((target-c)/(c-stop) if stop<c<target else None))
        if c<=stop or c>=target or c>cap or result["ma5_overextended"]:
            result["status"]="ENTRY_GEOMETRY_REJECTED"
        elif setup["status"]=="WAITING_BREAKOUT" and pullback_lo<=c<=pullback_hi:
            result["status"]="PULLBACK_WATCH"
        elif setup["status"]=="BREAKOUT_CANDIDATE" and neckline<c<=break_hi:
            result["status"]="BREAKOUT_WATCH"
        else:
            result["status"]="OUTSIDE_ENTRY_ZONE"
        return result
