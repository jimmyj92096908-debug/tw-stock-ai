"""Causal volume evidence for V95 wave candidates, not execution signals."""
from decimal import Decimal, InvalidOperation, localcontext
from scripts import v95_wave_structure_research as wave

def volume(x):
    if x is None:
        return None
    if isinstance(x,bool):
        raise ValueError("VOLUME")
    try:
        v=Decimal(str(x))
    except (InvalidOperation,TypeError):
        raise ValueError("VOLUME") from None
    if not v.is_finite() or v<0 or v>Decimal("1e18") or v!=v.to_integral_value():
        raise ValueError("VOLUME")
    return v

def mean(values):
    if not values or any(v is None for v in values):
        return None
    return sum(values)/len(values)

def ratio(a,b):
    return None if a is None or b is None or b<=0 else a/b

def encode(x):
    return None if x is None else str(x)

def evidence(rows,*,left=3,right=3,lookback=20,price_basis="raw"):
    """Current closed-bar evidence. Missing volumes never become zero."""
    if type(lookback) is not int or not 2<=lookback<=120:
        raise ValueError("VOLUME_LOOKBACK")
    rows=list(rows)
    bars=wave.validate(rows)
    vols=[volume(r.get("volume")) for r in rows]
    setup=wave.analyze(rows,left=left,right=right,price_basis=price_basis)
    result={"as_of":setup["as_of"],"wave_status":setup["status"],
            "status":"INSUFFICIENT_VOLUME_EVIDENCE","research_only":True,
            "volume_unit_independently_verified":False,"historical_availability_verified":False,
            "calendar_continuity_verified":False,"corporate_actions_verified":False,
            "trade_authorized":False,"model_release":"BLOCKED"}
    if not bars:
        return result
    with localcontext() as ctx:
        ctx.prec=34
        prior=mean(vols[-lookback-1:-1]) if len(vols)>lookback else None
        rv=ratio(vols[-1],prior)
        result.update(current_volume=encode(vols[-1]),prior_mean_volume=encode(prior),
                      relative_volume=encode(rv),high_volume_bearish=None if rv is None else
                      rv>=2 and bars[-1].close<bars[-1].open)
        if "prior_low" not in setup:
            return result
        positions={b.day:i for i,b in enumerate(bars)}
        l,h,p=(positions[setup[k]["date"]] for k in ("prior_low","prior_high","pullback_low"))
        # Largest volume of the first three up-close sessions WITHIN the
        # first three sessions after the prior swing low, capped at its high.
        early=list(range(l+1,min(l+4,h+1)))
        impulse=[i for i in early if bars[i].close>bars[i-1].close]
        ref_i=None
        if early and all(vols[i] is not None for i in early) and impulse:
            ref_i=max(impulse,key=lambda i:vols[i])
        ref=vols[ref_i] if ref_i is not None else None
        equal=ratio(vols[-1],ref)
        impulse_mean=mean(vols[l+1:h+1])
        pullback_mean=mean(vols[h+1:p+1])
        contraction=ratio(pullback_mean,impulse_mean)
        result.update(impulse_reference_date=bars[ref_i].day if ref_i is not None else None,
                      impulse_reference_volume=encode(ref),equal_volume_ratio=encode(equal),
                      pullback_volume_over_impulse=encode(contraction),
                      equal_volume_confirmed=None if equal is None else equal>=1,
                      relative_volume_confirmed=None if rv is None else rv>=Decimal("1.5"),
                      pullback_contraction=None if contraction is None else contraction<1)
        if setup["status"]!="BREAKOUT_CANDIDATE":
            result["status"]="NOT_FRESH_BREAKOUT"
        elif equal is not None and rv is not None:
            result["status"]="VOLUME_CONFIRMED_BREAKOUT_CANDIDATE" if equal>=1 and rv>=Decimal("1.5") and not result["high_volume_bearish"] else "BREAKOUT_VOLUME_NOT_CONFIRMED"
        return result

def followthrough(rows,breakout_date,*,left=3,right=3,lookback=20,price_basis="raw"):
    """Replay the original breakout prefix; no hindsight pivot replacement."""
    rows=list(rows)
    bars=wave.validate(rows)
    positions={b.day:i for i,b in enumerate(bars)}
    if breakout_date not in positions:
        raise ValueError("BREAKOUT_DATE")
    i=positions[breakout_date]
    start=rows[:i+1]
    initial=evidence(start,left=left,right=right,lookback=lookback,price_basis=price_basis)
    setup=wave.analyze(start,left=left,right=right,price_basis=price_basis)
    if setup["status"]!="BREAKOUT_CANDIDATE":
        raise ValueError("NOT_ORIGINAL_BREAKOUT")
    neckline=Decimal(setup["neckline"])
    invalidation=Decimal(setup["invalidation_low"])
    vols=[volume(r.get("volume")) for r in rows]
    records=[]
    for j in range(i+1,len(rows)):
        b=bars[j]
        prior=mean(vols[j-lookback:j]) if j>=lookback else None
        rv=ratio(vols[j],prior)
        records.append({"date":b.day,"relative_volume":encode(rv),
                        "close_above_neckline":b.close>neckline,
                        "structure_breached":b.low<invalidation,
                        "high_volume_bearish":None if rv is None else rv>=2 and b.close<b.open,
                        "normal_volume":None if rv is None else Decimal(".5")<=rv<=Decimal("1.5")})
    return {"breakout_date":breakout_date,"original_volume_status":initial["status"],
            "as_of":bars[-1].day,"neckline":str(neckline),"sessions":records,
            "failed_breakout_seen":any(not r["close_above_neckline"] for r in records),
            "structure_breach_seen":any(r["structure_breached"] for r in records),
            "research_only":True,"trade_authorized":False,"model_release":"BLOCKED"}
