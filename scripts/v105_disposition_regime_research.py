"""Point-in-time disposition research adapter for V102/V103.
Caller-supplied dated evidence, not authenticated exchange data.
Never infer normal trading from absence of a notice.
"""
from datetime import datetime,timedelta
from decimal import Decimal as D
from scripts import v100_main_trend_factors as trend
from scripts import v101_relative_strength_integration as rs
from scripts import v103_staged_position_research as position

def stamp(s):
    if not isinstance(s,str):
        raise ValueError("TIMESTAMP")
    t=datetime.fromisoformat(s)
    if t.utcoffset()!=timedelta(hours=8):
        raise ValueError("TAIPEI_OFFSET")
    return t

def text(x):
    if not isinstance(x,str) or not x.strip():
        raise ValueError("NOTICE_TEXT")
    return x

def snapshot(calendar,market,stock_id,session,cutoff,notices,coverage):
    """Latest visible revision per notice ID. Announced intervals are inclusive.
    Coverage must explicitly attest both attention and disposition sources for
    the session. A coverage claim is not independent historical certification.
    Cutoff must be on the session date or earlier; pre-open vs close is caller
    supplied. Future schedules are not future observed trading outcomes.
    """
    rs.identity(market,stock_id)
    cal=list(map(trend.day,calendar))
    if cal!=sorted(set(cal)) or session not in cal:
        raise ValueError("CALENDAR")
    t=stamp(cutoff)
    if t.date().isoformat()>session:
        raise ValueError("CUTOFF_AFTER_SESSION")
    seen={}; latest={}
    for n in notices:
        if (n["market"],n["stock_id"])!=(market,stock_id):
            raise ValueError("NOTICE_IDENTITY")
        ident=text(n["notice_id"])
        kind=n["kind"]
        if kind not in ("attention","disposition"):
            raise ValueError("NOTICE_KIND")
        announced=stamp(n["announced_at"]); available=stamp(n["available_at"])
        if available<announced:
            raise ValueError("NOTICE_TIME_ORDER")
        a,b=map(trend.day,(n["start"],n["end"]))
        if a>b or (kind=="attention" and a!=b):
            raise ValueError("NOTICE_INTERVAL")
        if type(n["cancelled"]) is not bool:
            raise ValueError("NOTICE_CANCELLED")
        text(n["source"]);text(n["reason"])
        if kind=="disposition":
            minutes=n["matching_minutes"]
            if minutes is not None and (type(minutes) is not int or not 1<=minutes<=1440):
                raise ValueError("MATCHING_MINUTES")
            for k in ("precollection","credit_restricted"):
                if n[k] is not None and type(n[k]) is not bool:
                    raise ValueError("MEASURE")
        if available>t:
            continue
        key=(ident,announced)
        if key in seen and seen[key]!=n:
            raise ValueError("REVISION_CONFLICT")
        seen[key]=n
        if ident in latest and latest[ident]["kind"]!=kind:
            raise ValueError("NOTICE_KIND_CHANGED")
        if ident not in latest or announced>stamp(latest[ident]["announced_at"]):
            latest[ident]=n
    complete={}
    for c in coverage:
        if c["market"]!=market or c["kind"] not in ("attention","disposition") or c["session"] not in cal:
            raise ValueError("COVERAGE_SCOPE")
        observed=stamp(c["available_at"])
        if type(c["complete"]) is not bool:
            raise ValueError("COVERAGE_FLAG")
        text(c["source"])
        if observed<=t:
            k=(c["kind"],c["session"])
            if k not in complete or observed>complete[k][0]:
                complete[k]=(observed,c["complete"])
            elif observed==complete[k][0] and c["complete"]!=complete[k][1]:
                raise ValueError("COVERAGE_CONFLICT")
    def covered(kind,d):
        return complete.get((kind,d),(None,False))[1]
    live=[n for n in latest.values() if not n["cancelled"]]
    active=[n for n in live if n["kind"]=="disposition" and n["start"]<=session<=n["end"]]
    attention={n["start"] for n in live if n["kind"]=="attention"}
    i=cal.index(session)
    past=cal[max(0,i-19):i+1]
    known_attention_count=len(attention.intersection(past))
    attention_count=known_attention_count if len(past)==20 and all(covered("attention",d) for d in past) else None
    state="DISPOSITION" if active else "NORMAL_DISPOSITION_STATUS" if covered("disposition",session) else "UNKNOWN"
    measures=None
    if len(active)==1:
        n=active[0]
        measures={k:n[k] for k in ("notice_id","reason","start","end","matching_minutes","precollection","credit_restricted")}
        measures["elapsed_scheduled_sessions"]=sum(n["start"]<=d<=session for d in cal) if cal[0]<=n["start"] else None
        measures["remaining_scheduled_sessions"]=sum(session<d<=n["end"] for d in cal) if cal[-1]>=n["end"] else None
    recent=[n for n in live if n["kind"]=="disposition" and n["end"]<session]
    last_end=max((n["end"] for n in recent),default=None)
    recovery=None
    if state=="NORMAL_DISPOSITION_STATUS" and last_end is not None:
        days=[d for d in cal if last_end<d<=session]
        if cal[0]<=last_end and all(covered("disposition",d) for d in days):
            recovery=len(days)
    return {"market":market,"stock_id":stock_id,"session":session,"cutoff":cutoff,
            "state":state,"attention":True if session in attention else False if covered("attention",session) else None,
            "attention_days20":attention_count,"known_attention_days20_lower_bound":known_attention_count,
            "active_notice_count":len(active),"measures":measures,"overlap_requires_review":len(active)>1,
            "scheduled_recovery_sessions":recovery,"source_authenticity_verified":False,
            "historical_availability_verified":False,"normal_disposition_status_not_execution_proof":True,
            "research_only":True,"trade_authorized":False,"model_release":"BLOCKED"}

def guard_signal(signal,status,volume_history,calendar):
    """Preserve risk/exit states. Block new risk while restricted or unknown.
    A contaminated prior-20-session volume baseline cannot confirm a fresh breakout
    or normal pullback. Keep original regime for research and explainability.
    """
    identity=(signal["market"],signal["stock_id"],signal["as_of"])
    if identity!=(status["market"],status["stock_id"],status["session"]):
        raise ValueError("SIGNAL_STATUS_IDENTITY")
    cal=list(map(trend.day,calendar))
    if cal!=sorted(set(cal)) or signal["as_of"] not in cal:
        raise ValueError("CALENDAR")
    i=cal.index(signal["as_of"])
    expected=cal[max(0,i-20):i+1]
    history=list(volume_history)
    if [x["session"] for x in history]!=expected or any((x["market"],x["stock_id"])!=identity[:2] for x in history):
        raise ValueError("VOLUME_HISTORY_SCOPE")
    if history[-1]!=status:
        raise ValueError("CURRENT_STATUS_MISMATCH")
    normal=status["state"]=="NORMAL_DISPOSITION_STATUS"
    clean=len(expected)==21 and all(x["state"]=="NORMAL_DISPOSITION_STATUS" for x in history)
    original=signal["regime"]
    if original not in position.REGIMES:
        raise ValueError("REGIME")
    blocked=original in position.ENTRY and not (normal and clean)
    unconfirmed=original=="NORMAL_PULLBACK_CANDIDATE" and not clean
    guarded=dict(signal)
    if blocked or unconfirmed:
        guarded["regime"]="UPTREND_UNCONFIRMED"
    guarded.update(original_regime=original,disposition_state=status["state"],
        new_risk_blocked=blocked,prior20_volume_baseline_comparable_by_disposition=clean,
        longer_volume_windows_not_certified=True,
        volume_confirmation_requires_review=not clean,
        disposition_alone_forces_exit=False,trade_authorized=False,model_release="BLOCKED")
    return guarded

def guard_fill(row,status,*,market,stock_id):
    """Conservative V103 replay: restricted/unknown daily OHLC cannot prove
    fillability. A stop remains active, but a triggered uncertain fill halts
    replay under V103 rather than fabricating sale proceeds.
    """
    if (market,stock_id,row["date"])!=(status["market"],status["stock_id"],status["session"]):
        raise ValueError("FILL_STATUS_IDENTITY")
    t=stamp(status["cutoff"])
    if t>stamp(row["date"]+"T09:00:00+08:00"):
        raise ValueError("FILL_STATUS_AFTER_OPEN")
    fill=row.get("assumed_fillable",False)
    if type(fill) is not bool:
        raise ValueError("FILL_ASSUMPTION")
    return {**row,"assumed_fillable":fill and status["state"]=="NORMAL_DISPOSITION_STATUS"}
