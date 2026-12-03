"""Conservative daily execution evidence adapter for V103.

Pre-open restrictions affect decisions. Daily OHLC outcomes affect only
execution uncertainty, never a preceding signal. Bounds and trading status
must be supplied as dated evidence, not inferred from a universal limit rate.
No order book, exchange authentication, or verified fills.
"""
from scripts import v95_wave_structure_research as wave
from scripts import v105_disposition_regime_research as disp
from scripts import v101_relative_strength_integration as rs
from scripts import v103_staged_position_research as position

STATES={"NORMAL","RESTRICTED","HALTED","UNKNOWN"}
LIMITS={"BOUNDED","NO_LIMIT","UNKNOWN"}
BASES={"COMPARABLE","CHANGED","UNKNOWN"}

def preopen(market,stock_id,session,evidence):
    rs.identity(market,stock_id)
    disp.trend.day(session)
    if evidence is None:
        return {"trading_state":"UNKNOWN","limit_mode":"UNKNOWN",
                "price_basis_status":"UNKNOWN","lower":None,"upper":None}
    if (evidence["market"],evidence["stock_id"],evidence["session"])!=(market,stock_id,session):
        raise ValueError("EXECUTION_IDENTITY")
    if disp.stamp(evidence["available_at"])>disp.stamp(session+"T09:00:00+08:00"):
        raise ValueError("EXECUTION_EVIDENCE_AFTER_OPEN")
    disp.text(evidence["source"])
    state=evidence["trading_state"]
    mode=evidence["limit_mode"]
    basis=evidence["price_basis_status"]
    if state not in STATES or mode not in LIMITS or basis not in BASES:
        raise ValueError("EXECUTION_STATE")
    lower,upper=evidence.get("lower"),evidence.get("upper")
    if mode=="BOUNDED":
        lower,upper=wave.number(lower),wave.number(upper)
        if lower>=upper:
            raise ValueError("LIMIT_BOUNDS")
    elif lower is not None or upper is not None:
        raise ValueError("UNEXPECTED_LIMIT_BOUNDS")
    return {"trading_state":state,"limit_mode":mode,"price_basis_status":basis,
            "lower":lower,"upper":upper}

def adapt(row,*,market,stock_id,evidence=None,disposition=None):
    """Return modified row plus diagnostic. All fills remain assumptions.

    Opening at upper bound makes modeled buy uncertain; lower-bound touch
    makes modeled sell uncertain for the entire day (deliberately conservative
    because V103 has one sell-side flag). An all-day bound is not proof of lock.
    """
    b=wave.validate([row])[0]
    d=b.day
    e=preopen(market,stock_id,d,evidence)
    if disposition is not None:
        if (disposition["market"],disposition["stock_id"],disposition["session"])!=(market,stock_id,d):
            raise ValueError("DISPOSITION_IDENTITY")
        if disp.stamp(disposition["cutoff"])>disp.stamp(d+"T09:00:00+08:00"):
            raise ValueError("DISPOSITION_AFTER_OPEN")
        ds=disposition["state"]
        if ds not in ("NORMAL_DISPOSITION_STATUS","DISPOSITION","UNKNOWN"):
            raise ValueError("DISPOSITION_STATE")
    else:
        ds="UNKNOWN"
    base=row.get("assumed_fillable",False)
    old_buy=row.get("assumed_buy_fillable",base)
    old_sell=row.get("assumed_sell_fillable",base)
    old_risk=row.get("new_risk_permitted",True)
    if any(type(x) is not bool for x in (base,old_buy,old_sell,old_risk)):
        raise ValueError("FILL_ASSUMPTION")
    state=e["trading_state"];mode=e["limit_mode"];basis=e["price_basis_status"]
    if state=="HALTED":
        raise ValueError("FULL_HALT_WITH_PRESENT_BAR")
    lower,upper=e["lower"],e["upper"]
    if mode=="BOUNDED" and not lower<=b.low<=b.high<=upper:
        raise ValueError("BAR_OUTSIDE_SUPPLIED_LIMITS")
    buy_bound=mode=="BOUNDED" and b.open==upper
    sell_bound=mode=="BOUNDED" and b.low==lower
    upper_day=mode=="BOUNDED" and b.low==upper
    lower_day=mode=="BOUNDED" and b.high==lower
    comparable=basis=="COMPARABLE"
    preopen_ok=state=="NORMAL" and ds=="NORMAL_DISPOSITION_STATUS" and mode!="UNKNOWN" and comparable
    new_risk=old_risk and preopen_ok
    buy=base and old_buy and preopen_ok and not buy_bound
    sell=base and old_sell and preopen_ok and not sell_bound
    reasons=[]
    if state!="NORMAL": reasons.append("TRADING_"+state)
    if ds!="NORMAL_DISPOSITION_STATUS": reasons.append("DISPOSITION_"+ds)
    if mode=="UNKNOWN": reasons.append("LIMIT_UNKNOWN")
    if not comparable: reasons.append("PRICE_BASIS_"+basis)
    if buy_bound: reasons.append("OPEN_AT_UPPER_BOUND")
    if sell_bound: reasons.append("LOWER_BOUND_TOUCHED")
    return {**row,"new_risk_permitted":new_risk,
            "assumed_buy_fillable":buy,"assumed_sell_fillable":sell}, {
        "date":d,"trading_state":state,"disposition_state":ds,"limit_mode":mode,
        "price_basis_status":basis,"upper_bound_all_day_candidate":upper_day,
        "lower_bound_all_day_candidate":lower_day,"new_risk_permitted":new_risk,
        "buy_fill_assumption":buy,"sell_fill_assumption":sell,"reasons":reasons,
        "daily_bounds_are_not_queue_or_fill_proof":True,
        "retrospective_bar_not_used_for_preopen_decision":True}

def replay(calendar,rows,signals,*,market,stock_id,execution_evidence,
           disposition_evidence,close_disposition_evidence=(),**options):
    """Strict comparison-basis wrapper. Unknown or changed basis quarantines
    the whole path before calling V103, not an ex-post trade selection rule.
    Missing bars are not fabricated; V103 terminates at missing sessions.
    """
    cal=list(map(disp.trend.day,calendar))
    if cal!=sorted(set(cal)) or options["start_date"] not in cal or options["end_date"] not in cal or options["start_date"]>=options["end_date"]:
        raise ValueError("CALENDAR")
    def index(items):
        out={}
        for item in items:
            d=item["session"]
            if (item["market"],item["stock_id"])!=(market,stock_id) or d not in cal or d in out:
                raise ValueError("EVIDENCE_SCOPE")
            out[d]=item
        return out
    ex=index(execution_evidence); ds=index(disposition_evidence)
    close_ds=index(close_disposition_evidence)
    for d,x in close_ds.items():
        if disp.stamp(x["cutoff"])!=disp.stamp(d+"T13:30:00+08:00"):
            raise ValueError("CLOSE_STATUS_CUTOFF")
        if x["state"] not in ("NORMAL_DISPOSITION_STATUS","DISPOSITION","UNKNOWN"):
            raise ValueError("DISPOSITION_STATE")
    rows=list(rows)
    wave.validate(rows)
    if not rows:
        raise ValueError("EMPTY_ROWS")
    first=cal.index(rows[0]["date"]); end=cal.index(options["end_date"])
    if first>cal.index(options["start_date"]) or any(x["date"] not in cal or x["date"]>options["end_date"] for x in rows):
        raise ValueError("ROW_SCOPE")
    guarded=[]
    used=set()
    for s in signals:
        d=s["as_of"]
        if (s["market"],s["stock_id"])!=(market,stock_id) or d not in cal or not options["start_date"]<=d<=options["end_date"] or d in used:
            raise ValueError("SIGNAL_SCOPE")
        used.add(d)
        i=cal.index(d)
        hist=[close_ds.get(x) or disp.snapshot(cal,market,stock_id,x,x+"T13:30:00+08:00",[],[]) for x in cal[max(0,i-20):i+1]]
        guarded.append(disp.guard_signal(s,hist[-1],hist,cal))
    adapted=[]; diagnostics=[]
    # Basis required throughout the warmup and outcome window, including
    # absent bars. This quarantine may use later outcomes, never entry inputs.
    invalid=[]
    for d in cal[first:end+1]:
        e=preopen(market,stock_id,d,ex.get(d))
        if e["price_basis_status"]!="COMPARABLE":
            invalid.append(d)
    for row in rows:
        d=row["date"]
        a,diag=adapt(row,market=market,stock_id=stock_id,evidence=ex.get(d),disposition=ds.get(d))
        adapted.append(a); diagnostics.append(diag)
    result=None
    if not invalid:
        result=position.simulate(cal,adapted,guarded,market=market,stock_id=stock_id,**options)
    return {"status":"PRICE_BASIS_QUARANTINED" if invalid else "EXECUTION_SCENARIO_REPLAYED",
            "basis_unknown_or_changed_dates":invalid,"daily_diagnostics":diagnostics,
            "guarded_signals":guarded,"close_status_cutoff_is_research_assumption":True,
            "position_scenario":result,"basis_quarantine_is_retrospective_not_signal_filter":True,
            "source_authenticity_verified":False,"corporate_actions_verified":False,
            "historical_availability_verified":False,"fillability_verified":False,
            "pending_execution_not_modeled":True,"research_only":True,
            "approved_training_rows":0,"trade_authorized":False,"model_release":"BLOCKED"}
