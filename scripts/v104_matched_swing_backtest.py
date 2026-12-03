"""Matched single-entry price-path exit research, no orders or fitted model.

A common administrative endpoint is not a forced sale for runner policies.
Their open marks include hypothetical liquidation costs for comparability;
realized-only outcomes are reported separately.
"""
from decimal import Decimal as D, localcontext
from scripts import v95_wave_structure_research as wave
from scripts import v99_trailing_lifecycle_research as trail
from scripts import v103_staged_position_research as staged

HORIZONS=(20,40,60)
RUNNERS=("fixed_stop","fixed_target","atr2","atr3","atr4","swing_low","ma20","percent10")
ARMS=tuple("hold"+str(n) for n in HORIZONS)+RUNNERS

def enc(x):
    return None if x is None else str(x)

def compare(calendar,rows,*,signal_date,end_date,initial_stop,entry_cap,target,
            buy_cost,sell_cost,slippage):
    with localcontext() as ctx:
        ctx.prec=34
        cal=list(map(trail.day,calendar))
        if cal!=sorted(set(cal)) or signal_date not in cal or end_date not in cal:
            raise ValueError("CALENDAR")
        si,ei=cal.index(signal_date),cal.index(end_date)
        if ei-si<max(HORIZONS):
            raise ValueError("COMMON_WINDOW_TOO_SHORT")
        rows=list(rows)
        bars=wave.validate(rows)
        dates=[b.day for b in bars]
        if not dates or dates[0]>signal_date or any(d not in cal or d>end_date for d in dates):
            raise ValueError("ROW_SCOPE")
        start=cal.index(dates[0])
        lookup=dict(zip(dates,rows,strict=True))
        if any(d not in lookup for d in cal[start:si+1]):
            raise ValueError("MISSING_SIGNAL_HISTORY")
        stop,cap,tgt=map(wave.number,(initial_stop,entry_cap,target))
        if not stop<cap<tgt or stop>=wave.number(lookup[signal_date]["close"]):
            raise ValueError("ENTRY_GEOMETRY")
        bc,sc,sl=map(staged.fraction,(buy_cost,sell_cost,slippage))
        if max(bc,sc,sl)>=D(".1"):
            raise ValueError("COST")
        result={"signal_date":signal_date,"common_end":end_date,"entry_date":cal[si+1],
                "status":"UNKNOWN_COMMON_PATH","arms":{},"common_mfe":None,"common_mae":None,
                "costs_included":True,"entry_cap_basis":"raw_open",
                "runner_marks_are_not_realized":True,"common_mfe_is_ex_post_only":True,
                "research_only":True,"fillability_verified":False,"corporate_actions_verified":False,
                "trade_authorized":False,"model_release":"BLOCKED"}
        ed=cal[si+1]
        if ed not in lookup:
            return {**result,"unknown_date":ed}
        price=wave.number(lookup[ed]["open"])
        if not stop<price<=cap:
            return {**result,"status":"ENTRY_REJECTED_OPEN"}
        if type(lookup[ed].get("assumed_fillable",False)) is not bool:
            raise ValueError("FILL_ASSUMPTION")
        if not lookup[ed].get("assumed_fillable",False):
            return {**result,"status":"UNKNOWN_ENTRY_FILL","unknown_date":ed}
        # A known early exit does not make a missing common-window high known.
        missing=[d for d in cal[si+1:ei+1] if d not in lookup]
        if missing:
            return {**result,"unknown_date":missing[0]}
        path=[wave.validate([lookup[d]])[0] for d in cal[si+1:ei+1]]
        for b in path:
            if type(lookup[b.day].get("assumed_fillable",False)) is not bool:
                raise ValueError("FILL_ASSUMPTION")
        mfe=max(D(0),max(b.high for b in path)/price-1)
        mae=min(D(0),min(b.low for b in path)/price-1)
        paid=price*(1+sl)*(1+bc)
        def net(raw):
            return raw*(1-sl)*(1-sc)/paid-1
        result.update(entry_price=str(price),entry_all_in_price=str(paid),common_mfe=str(mfe),
                      common_mae=str(mae),status="MATCHED_SCENARIO_COMPLETE")
        for name in ARMS:
            horizon=int(name[4:]) if name.startswith("hold") else None
            end=cal[si+horizon] if horizon else end_date
            policy="fixed_stop" if horizon else name
            subset=[r for r in rows if r["date"]<=end]
            a=trail.simulate(cal,subset,signal_date=signal_date,end_date=end,
                initial_stop=stop,entry_cap=cap,policy=policy,
                target=tgt if policy=="fixed_target" else None)
            raw=exit_day=reason=None
            realized=False
            if a["status"]=="EXITED_SCENARIO":
                raw=D(a["exit_price"]);exit_day=a["exit_date"];reason=a["exit_reason"];realized=True
            elif a["status"]=="OPEN_CENSORED":
                if horizon:
                    if lookup[end].get("assumed_fillable",False):
                        raw=D(a["last_observed_close"]);exit_day=end;reason="SCHEDULED_CLOSE";realized=True
                    else:
                        reason="UNKNOWN_SCHEDULED_CLOSE_FILL"
                else:
                    raw=D(a["last_observed_close"]);reason="OPEN_LIQUIDATION_MARK_ONLY"
            else:
                reason=a["status"]
            value=None if raw is None else net(raw)
            # Common-date wealth after sale remains cash. Open runner marks are
            # hypothetical liquidation values, not confirmed close execution.
            stop_day=exit_day or end
            marks=[D(1)]
            for b in path:
                if b.day<stop_day:
                    marks.append(1+net(b.close))
                elif value is not None:
                    marks.append(1+value)
            peak=D(1);drawdown=D(0)
            for m in marks:
                peak=max(peak,m);drawdown=min(drawdown,m/peak-1)
            capture=None if value is None or mfe<=0 else value/mfe
            continuation={}
            for n in (5,20):
                j=cal.index(exit_day) if exit_day else None
                continuation[str(n)]=enc(max(b.high for b in path if exit_day<b.day<=cal[j+n])/raw-1) if j is not None and j+n<=ei else None
            known_peak=max([price,raw]+[b.high for b in path if exit_day is None or b.day<exit_day]) if raw is not None else None
            giveback=None if known_peak is None else 1-raw/known_peak
            result["arms"][name]={"status":reason,"exit_date":exit_day,
                "realized":realized,"open_censored":a["status"]=="OPEN_CENSORED" and not horizon,
                "realized_net_return":enc(value) if realized else None,
                "common_end_net_wealth_return":enc(value),
                "common_mfe_capture_ratio":enc(capture),
                "common_mfe_less_net_return":enc(None if value is None else mfe-value),
                "known_preexit_high_giveback_fraction":enc(giveback),
                "exit_day_high_excluded_from_giveback":True,
                "single_position_close_mark_drawdown":enc(drawdown) if value is not None else None,
                "holding_sessions":cal.index(exit_day or end)-si if value is not None else None,
                "post_exit_high_vs_exit_price":continuation}
        if any(a["common_end_net_wealth_return"] is None for a in result["arms"].values()):
            result["status"]="PARTIAL_UNKNOWN_ARM"
        return result

def summarize(records):
    """Only fully matched known arms contribute to paired means.
    Returns are per-entry diagnostics, not portfolio NAV or CAGR.
    """
    records=list(records)
    matched=[r for r in records if r["status"]=="MATCHED_SCENARIO_COMPLETE"]
    out={}
    for arm in ARMS:
        a=[r["arms"][arm] for r in matched]
        values=[D(x["common_end_net_wealth_return"]) for x in a]
        realized=[D(x["realized_net_return"]) for x in a if x["realized"]]
        captures=[D(x["common_mfe_capture_ratio"]) for x in a if x["common_mfe_capture_ratio"] is not None]
        wins=sum(x>0 for x in realized)
        loss=-sum(x for x in realized if x<0)
        gains=sum(x for x in realized if x>0)
        def avg(field):
            x=[D(y[field]) for y in a if y[field] is not None]
            return enc(sum(x)/len(x)) if x else None
        follow={}
        for n in ("5","20"):
            x=[D(y["post_exit_high_vs_exit_price"][n]) for y in a if y["post_exit_high_vs_exit_price"][n] is not None]
            follow[n]={"known":len(x),"mean_high_vs_exit":enc(sum(x)/len(x)) if x else None}
        out[arm]={"matched":len(a),"realized":len(realized),"open_censored":sum(x["open_censored"] for x in a),
            "mean_common_end_net_return":enc(sum(values)/len(values)) if values else None,
            "mean_common_mfe_capture":enc(sum(captures)/len(captures)) if captures else None,
            "capture_denominator_count":len(captures),
            "mean_holding_sessions":avg("holding_sessions"),
            "mean_single_position_drawdown":avg("single_position_close_mark_drawdown"),
            "mean_known_preexit_high_giveback":avg("known_preexit_high_giveback_fraction"),
            "post_exit_continuation":follow,
            "realized_win_rate":enc(D(wins)/len(realized)) if realized else None,
            "realized_profit_factor":enc(gains/loss) if loss else None,
            "mean_paired_delta_vs_hold20":enc(sum(x-D(r["arms"]["hold20"]["common_end_net_wealth_return"]) for x,r in zip(values,matched))/len(values)) if values else None}
    return {"candidate_count":len(records),"matched_count":len(matched),"excluded_unmatched_count":len(records)-len(matched),
            "arms":out,"portfolio_performance":False,"no_arm_selected":True}
