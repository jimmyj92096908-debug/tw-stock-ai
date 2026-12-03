"""Causal, descriptive main-trend regimes. Not a fitted predictor or execution.
All observations are caller supplied; source authenticity remains unverified.
"""
from decimal import Decimal as D, localcontext
from scripts import v95_wave_structure_research as wave
from scripts import v96_volume_breakout_research as volume
from scripts import v97_trend_entry_research as entry
from scripts import v98_chip_swing_research as chip
from scripts import v100_main_trend_factors as trend
from scripts import v101_relative_strength_integration as rs

def all3(*values):
    if any(x is False for x in values):
        return False
    return None if any(x is None for x in values) else True

def any3(*values):
    if any(x is True for x in values):
        return True
    return None if any(x is None for x in values) else False

def positive(x):
    return None if x is None else D(x)>0

def classify(f):
    """Ordered research hypotheses; no optimized weights or probabilities."""
    if f["support_close_broken"] is True:
        return "STRUCTURAL_REVERSAL_RISK"
    if f["support_intraday_breached"] is True:
        return "SUPPORT_BREACH_WARNING"
    if f["bearish_alignment"] is True:
        return "BEARISH_TREND_RISK"
    if f["prior_support_close_broken"] is True:
        return "STRUCTURE_REBUILD_REQUIRED"
    if f["trend_alignment"] is True and f["higher_high_higher_low"] is True:
        if any3(f["high_volume_bearish"],f["chip_warning"],f["relative_weakness"]) is True:
            return "UPTREND_DETERIORATION_WARNING"
        if all3(f["fresh_high_breakout"],f["relative_volume_confirmed"],f["market_leadership"]) is True:
            return "CONTINUATION_BREAKOUT_CANDIDATE"
        if all3(f["down_close"],f["volume_contraction"],f["above_ma60"],f["support_intact"],f["market_leadership"]) is True:
            return "NORMAL_PULLBACK_CANDIDATE"
        if all3(f["market_leadership"],f["support_intact"]) is True:
            return "UPTREND_CONTINUATION_CANDIDATE"
        return "UPTREND_UNCONFIRMED"
    if all3(f["initial_breakout"],f["initial_volume_confirmed"],f["market_leadership"],f["above_ma60"]) is True:
        if any3(f["high_volume_bearish"],f["chip_warning"],f["relative_weakness"]) is not True:
            return "EARLY_BREAKOUT_CANDIDATE"
    if f["vcp_like"] is True:
        return "CONTRACTION_WATCH"
    if any(f[k] is None for k in ("trend_alignment","higher_high_higher_low","market_leadership")):
        return "INSUFFICIENT_TREND_EVIDENCE"
    return "MIXED_OR_UNCONFIRMED"

def analyze(calendar,rows,*,as_of,market,stock_id,benchmarks=(),membership=(),
            current_chip=None,previous_chip=None):
    """Closed bar only. Structural levels must already exist before this bar.
    Current weekly data is used only if V100 identifies a completed week.
    All price comparisons are raw price scenarios, not total returns.
    """
    key=rs.identity(market,stock_id)
    cal,rows,bars,i=trend.aligned(calendar,rows,as_of)
    refs=rs.index_rows(benchmarks,cal,as_of)
    mem=rs.memberships(membership,as_of).get(key)
    sector=mem["sector"] if mem else None
    with localcontext() as ctx:
        ctx.prec=34
        tf=trend.analyze(cal,rows,as_of=as_of,
                         market_reference=refs.get((market,"market",rs.MARKET_INDEX[market]),[]),
                         sector_reference=refs.get((market,"sector",sector),[]))
        fields=tf["fields"]
        ve=volume.evidence(rows)
        we=wave.analyze(rows)
        prev=bars[:-1]
        ps=wave.pivots(prev)
        highs=[p for p in ps if p.kind=="high"]
        lows=[p for p in ps if p.kind=="low"]
        high=highs[-1] if highs else None
        low=lows[-1] if lows else None
        b=bars[-1]
        hhhl=None if min(len(highs),len(lows))<2 else (
            highs[-1].price>highs[-2].price and lows[-1].price>lows[-2].price)
        broken=None if low is None else b.close<low.price
        intraday=None if low is None else b.low<low.price
        prior_broken=None if low is None else any(x.close<low.price for x in prev[low.index+1:])
        fresh=None if high is None else prev[-1].close<=high.price<b.close
        ma20,ma60=entry.sma(bars,20),entry.sma(bars,60)
        ma60up=positive(fields["ma60_slope5"])
        ma20up=positive(fields["ma20_slope5"])
        di=None if fields["di_plus14"] is None or fields["di_minus14"] is None else D(fields["di_plus14"])>D(fields["di_minus14"])
        bearish_di=None if fields["di_plus14"] is None or fields["di_minus14"] is None else D(fields["di_plus14"])<D(fields["di_minus14"])
        above=None if ma60 is None else b.close>=ma60
        week_up=all3(positive(fields["week_ma10_gap"]),positive(fields["week_ma10_slope1"]))
        alignment=all3(above,None if ma20 is None or ma60 is None else ma20>ma60,ma20up,ma60up,week_up,di)
        bearish=all3(None if above is None else not above,None if ma60up is None else not ma60up,bearish_di)
        lead=all3(positive(fields["rs_market20"]),positive(fields["rs_market60"]))
        weak=all3(None if fields["rs_market20"] is None else D(fields["rs_market20"])<0,
                  None if fields["rs_market60"] is None else D(fields["rs_market60"])<0)
        ce=chip.analyze(cal,as_of,market,stock_id,current_chip,previous_chip) if i>0 else None
        if i==0 and (current_chip is not None or previous_chip is not None):
            raise ValueError("LAG_HISTORY")
        chip_warning=None if ce is None else any3(*(ce["flags"][k] for k in (
            "joint_positive_to_negative20","selling_with_margin_surge",
            "lending_balance_surge","margin_short_balance_surge")))
        rv=ve.get("relative_volume")
        f={"support_close_broken":broken,"support_intraday_breached":intraday,
           "prior_support_close_broken":prior_broken,"support_intact":all3(None if intraday is None else not intraday,None if prior_broken is None else not prior_broken),
           "higher_high_higher_low":hhhl,"fresh_high_breakout":fresh,
           "trend_alignment":alignment,"bearish_alignment":bearish,"above_ma60":above,
           "completed_week_up":week_up,"market_leadership":lead,"relative_weakness":weak,
           "sector_leadership":all3(positive(fields["rs_sector20"]),positive(fields["rs_sector60"])),
           "down_close":None if not prev else b.close<prev[-1].close,
           "volume_contraction":None if rv is None else D(rv)<1,
           "relative_volume_confirmed":None if rv is None else D(rv)>=D("1.5"),
           "high_volume_bearish":ve.get("high_volume_bearish"),"chip_warning":chip_warning,
           "initial_breakout":we["status"]=="BREAKOUT_CANDIDATE",
           "initial_volume_confirmed":None if ve["status"]=="INSUFFICIENT_VOLUME_EVIDENCE" else ve["status"]=="VOLUME_CONFIRMED_BREAKOUT_CANDIDATE",
           "vcp_like":tf["vcp_like_contraction_candidate"]}
        return {"market":market,"stock_id":stock_id,"as_of":as_of,"regime":classify(f),
                "evidence":f,"unknown_evidence":[k for k,x in f.items() if x is None],
                "previously_confirmed_support":wave.describe(low,prev) if low else None,
                "previously_confirmed_resistance":wave.describe(high,prev) if high else None,
                "trend_factors":tf,"volume_evidence":ve,"chip_evidence":ce,"membership":mem,
                "rule_thresholds_calibrated":False,"probability":None,
                "state_is_not_order_or_fill":True,"historical_availability_verified":False,
                "corporate_actions_verified":False,"research_only":True,"approved_training_rows":0,
                "trade_authorized":False,"model_release":"BLOCKED"}
