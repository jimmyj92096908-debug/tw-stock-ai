"""V99 single-entry long runner/exit scenario, not an executable trading engine.

All prices are caller-supplied comparable research prices. Fillability is an
explicit assumption, never inferred from OHLC. No automatic order submission.
"""
from datetime import date
from decimal import Decimal as D, localcontext
from scripts import v95_wave_structure_research as wave
from scripts import v97_trend_entry_research as trend

POLICIES=("fixed_stop","fixed_target","atr2","atr3","atr4","swing_low","ma20","percent10")

def day(x):
    if not isinstance(x,str) or date.fromisoformat(x).isoformat()!=x:
        raise ValueError("DATE")
    return x

def candidate(policy,bars,peak,entry_index):
    if policy in ("fixed_stop","fixed_target"):
        return None
    if policy.startswith("atr"):
        a=trend.atr(bars)
        return None if a is None or a<=0 else peak-D(policy[-1])*a
    if policy=="percent10":
        return peak*D(".90")
    if policy=="ma20":
        return trend.sma(bars,20)
    if policy=="swing_low":
        lows=[p.price for p in wave.pivots(bars,3,3)
              if p.kind=="low" and p.index>=entry_index]
        return lows[-1] if lows else None
    raise ValueError("POLICY")

def simulate(calendar,rows,*,signal_date,end_date,initial_stop,entry_cap,
             policy="atr3",target=None):
    with localcontext() as ctx:
        ctx.prec=34
        return _simulate(calendar,rows,signal_date,end_date,initial_stop,entry_cap,policy,target)

def _simulate(calendar,rows,signal_date,end_date,initial_stop,entry_cap,policy,target):
    cal=list(map(day,calendar))
    if cal!=sorted(set(cal)) or signal_date not in cal or end_date not in cal:
        raise ValueError("CALENDAR")
    si,ei=cal.index(signal_date),cal.index(end_date)
    if ei<=si:
        raise ValueError("OBSERVATION_WINDOW")
    if policy not in POLICIES or (policy=="fixed_target")!=(target is not None):
        raise ValueError("POLICY_TARGET")
    stop,cap=wave.number(initial_stop),wave.number(entry_cap)
    tgt=wave.number(target) if target is not None else None
    if cap<=stop or (tgt is not None and tgt<=cap):
        raise ValueError("ENTRY_GEOMETRY")
    rows=list(rows)
    dates=[day(x["date"]) for x in rows]
    if dates!=sorted(set(dates)) or any(d not in cal or d>end_date for d in dates):
        raise ValueError("ROW_SCOPE")
    lookup=dict(zip(dates,rows,strict=True))
    if not dates or dates[0]>signal_date:
        raise ValueError("SIGNAL_HISTORY")
    start=cal.index(dates[0])
    if any(d not in lookup for d in cal[start:si+1]):
        raise ValueError("MISSING_SIGNAL_HISTORY")
    bars=wave.validate([lookup[d] for d in cal[start:si+1]])
    result={"policy":policy,"signal_date":signal_date,"end_date":end_date,
            "entry_date":None,"entry_price":None,"exit_date":None,"exit_price":None,
            "gross_price_return":None,"initial_stop":str(stop),"entry_cap":str(cap),
            "target":None if tgt is None else str(tgt),"sessions":[],
            "fixed_target_is_benchmark_only":True,"research_only":True,
            "fillability_is_assumed_not_verified":True,"calendar_independently_verified":False,
            "corporate_actions_verified":False,"historical_availability_verified":False,
            "costs_included":False,"trade_authorized":False,"model_release":"BLOCKED"}
    entry=peak=None
    for i in range(si+1,ei+1):
        d=cal[i]
        if d not in lookup:
            return {**result,"status":"UNKNOWN_MISSING_SESSION","unknown_date":d}
        row=lookup[d]
        b=wave.validate([row])[0]
        fill=row.get("assumed_fillable",False)
        if type(fill) is not bool:
            raise ValueError("FILL_ASSUMPTION")
        if entry is None:
            if not stop<b.open<=cap:
                return {**result,"status":"ENTRY_REJECTED_OPEN","observed_open":str(b.open)}
            if not fill:
                return {**result,"status":"UNKNOWN_ENTRY_FILL","unknown_date":d}
            entry=peak=b.open
            result.update(entry_date=d,entry_price=str(entry))
        rec={"date":d,"active_stop":str(stop),"peak_before_bar":str(peak),
             "next_stop":None,"next_stop_effective_date":None,"intrabar_ambiguous":False}
        result["sessions"].append(rec)
        price=reason=None
        # Only the stop frozen before this session may trigger. Opening gaps
        # precede intraday touches. When stop and target both touch, use stop.
        if b.open<=stop:
            price,reason=b.open,"STOP_OPEN_GAP"
        elif tgt is not None and b.open>=tgt:
            price,reason=b.open,"TARGET_OPEN_GAP"
        elif b.low<=stop:
            price,reason=stop,"STOP_TOUCH"
            rec["intrabar_ambiguous"]=tgt is not None and b.high>=tgt
        elif tgt is not None and b.high>=tgt:
            price,reason=tgt,"TARGET_TOUCH"
        if reason is not None:
            rec["trigger"]=reason
            if not fill:
                return {**result,"status":"UNKNOWN_EXIT_FILL","unknown_date":d}
            return {**result,"status":"EXITED_SCENARIO","exit_date":d,
                    "exit_price":str(price),"exit_reason":reason,
                    "gross_price_return":str(price/entry-1)}
        # This bar survived the old stop. Only now may its high and confirmed
        # structure raise the stop for the next eligible session.
        bars.append(b)
        peak=max(peak,b.high)
        p=candidate(policy,bars,peak,si-start+1)
        if p is not None:
            stop=max(stop,p)
        rec.update(peak_after_close=str(peak),next_stop=str(stop),
                   next_stop_effective_date=cal[i+1] if i+1<len(cal) else None)
    return {**result,"status":"OPEN_CENSORED","last_observed_close":str(bars[-1].close),
            "next_stop":str(stop),"unrealized_gross_price_return":str(bars[-1].close/entry-1)}
