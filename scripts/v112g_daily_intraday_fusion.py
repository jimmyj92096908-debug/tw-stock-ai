"""V112G: frozen daily watch geometry, retrospective score catalog and intraday fusion.

The V111H scores are historical research observations, never live predictions.
Caller-declared calendar, availability and account data remain unverified.
No network, model fitting, orders, account access or persistence.
"""
import argparse
from datetime import date,datetime,time,timedelta
from decimal import Decimal
import hashlib
import json
import math
from pathlib import Path
from scripts import v112f_portfolio_risk_observer as f

e=f.e;d=e.d;b=e.b
REPORT_SHA="3f6eb676942b0d11298bfd3abbdc4b552bfc7af23bab257bbba980207d0f9ed7"
BASE_SHA="f334ce32c447fd4c754c01b92a7a538e80eabfcc5d104451bed3b77280939832"
MAX_BYTES=16*1024*1024

def extract_scores(report):
    if (report["status"]!="V111H_DYNAMIC_HOLDING_RESEARCH_COMPLETE"
        or report["baseline_sha256"]!=BASE_SHA or report["research_rows"]!=1005064
        or report["signals"]!=96 or report["model_release"]!="BLOCKED"
        or report["trade_authorized"] is not False or report["model_selected"] is not False
        or report["historical_availability_verified"] is not False
        or report["actual_predictions_issued"]!=0 or report["approved_training_rows"]!=0):
        raise ValueError("RESEARCH_REPORT_SCOPE")
    scores={}
    for r in report["records"]:
        day=date.fromisoformat(r["date"])
        sid=f.symbol(r["stock_id"])
        market=r["market"];score=r["score"]
        if (day.year not in (2025,2026) or day>date(2026,11,27) or market not in ("twse","tpex")
            or type(score) not in (int,float) or not math.isfinite(score)):
            raise ValueError("RESEARCH_SCORE_SCOPE")
        k=(market,sid,day)
        if k in scores:raise ValueError("DUPLICATE_SCORE")
        scores[k]=score
    if len(scores)!=96:raise ValueError("SCORE_COUNTS")
    return scores

def load_scores(path):
    path=Path(path)
    if path.is_symlink() or not path.is_file():raise ValueError("REPORT_PATH")
    with path.open("rb") as source:
        raw=source.read(MAX_BYTES+1)
    if len(raw)>MAX_BYTES or hashlib.sha256(raw).hexdigest()!=REPORT_SHA:
        raise ValueError("REPORT_PIN")
    return extract_scores(json.loads(raw))

def daily_watch(calendar,history,session_date,available_at,now,*,comparable_basis_declared):
    cal=tuple(calendar);history=list(history)
    if (not cal or any(type(x) is not date or x.weekday()>=5 for x in cal)
        or list(cal)!=sorted(set(cal)) or type(session_date) is not date or session_date not in cal):
        raise ValueError("CALENDAR_SCOPE")
    i=cal.index(session_date)
    if i<e.WARMUP or len(history)!=e.WARMUP or [r["date"] for r in history]!=[
        x.isoformat() for x in cal[i-e.WARMUP:i]]:
        raise ValueError("HISTORY_SCOPE")
    av=b.local(available_at);now=b.local(now)
    if not datetime.combine(cal[i-1],time(13,30),b.TZ)<=av<=now<datetime.combine(session_date,time(9),b.TZ):
        raise ValueError("PREOPEN_AVAILABILITY")
    if comparable_basis_declared is not True:raise ValueError("PRICE_BASIS_REVIEW")
    result=e.trail.trend.analyze(history)
    if (result.get("wave_status") not in ("WAITING_BREAKOUT","BREAKOUT_CANDIDATE")
        or result.get("trend")!="BULLISH_ALIGNMENT"
        or result["status"]=="ENTRY_GEOMETRY_REJECTED"
        or result.get("breakout_zone") is None):
        return None
    plan=d.Plan(d.a.SYMBOL,cal[i-1],session_date,result["neckline"],result["structural_stop"],False)
    cap=b.price(result["breakout_zone"][1])
    if cap<=plan.breakout:raise ValueError("ENTRY_CAP")
    return plan,cap

def fusion(monitor,positions,cash,other_marks,limits,now,*,entry_cap=None,research_scores=None):
    if not isinstance(monitor,d.Monitor):raise ValueError("MONITOR_SCOPE")
    now=b.local(now);plan=monitor.plan
    if now.date()!=plan.session_date or (monitor.bridge.clock is not None and now<monitor.bridge.clock):
        raise ValueError("OBSERVATION_TIME")
    positions=list(positions);other_marks=list(other_marks)
    if not all(isinstance(x,f.Position) for x in positions) or not all(isinstance(x,f.Mark) for x in other_marks):
        raise ValueError("PORTFOLIO_SCOPE")
    held=[p for p in positions if p.symbol==plan.symbol]
    if len(held)>1 or bool(held)!=plan.holding or any(p.stop!=plan.stop for p in held):
        raise ValueError("PLAN_POSITION_PARITY")
    if any(m.symbol==plan.symbol for m in other_marks):raise ValueError("MONITOR_MARK_OVERRIDE")
    cap=None if entry_cap is None else b.price(entry_cap)
    if cap is not None and (plan.holding or cap<=plan.breakout):raise ValueError("CAP_SCOPE")
    snap=monitor.snapshot(now)
    marks=other_marks[:]
    if held and snap["last_price_is_current_candidate"]:
        marks.append(f.from_monitor(monitor,now))
    risk=f.assess(positions,cash,marks,limits,now)
    anomalies=[]
    if snap["last_price_is_current_candidate"]:
        for z in monitor.bridge.snapshot()["anomaly_candidates"]:
            end=datetime.fromisoformat(z["bar_end"])
            if timedelta(0)<=now-end<=timedelta(seconds=70):anomalies.append(z)
    score=None if research_scores is None else research_scores.get(("twse",plan.symbol,plan.reference_date))
    if score is not None and (type(score) not in (int,float) or not math.isfinite(score)):
        raise ValueError("SCORE_SCOPE")
    if snap["stop_level_observed_latched"] or any(r["status"]=="STOP_REVIEW_REQUIRED"
        or r.get("stop_observation_declared") is True for r in risk["positions"]):
        state="STOP_REVIEW_REQUIRED"
    elif not snap["last_price_is_current_candidate"]:
        state="MARKET_OBSERVATION_UNAVAILABLE"
    elif risk["review_required"]:
        state="PORTFOLIO_REVIEW_REQUIRED"
    elif plan.holding:
        state="HOLDING_OBSERVATION"
    elif snap["breakout_state"]=="ABOVE_CONFIRMED_BREAKOUT":
        last=Decimal(snap["last_observed_price"])
        state=("BREAKOUT_CAP_UNAVAILABLE" if cap is None else
            "ABOVE_ENTRY_CAP" if last>cap else
            "BREAKOUT_RETEST_OBSERVATION" if last<=plan.breakout else
            "BREAKOUT_OBSERVATION_UNVERIFIED")
    else:
        state="WATCH_OBSERVATION"
    return {"status":state,"symbol":plan.symbol,"session_date":plan.session_date.isoformat(),
        "reference_date":plan.reference_date.isoformat(),"entry_cap":str(cap) if cap is not None else None,
        "retrospective_base15_score":score,"research_score_used_for_decision":False,
        "historical_score_not_live_prediction":True,"daily_model_recomputed_intraday":False,
        "monitor":snap,"recent_observed_anomalies":anomalies,"portfolio":risk,
        "source_availability_verified":False,"calendar_verified":False,
        "position_verified":False,"live_provider_verified":False,
        "orders_submitted":0,"production_neon_writes":0,"line_messages_sent":0,
        "trade_authorized":False,"model_release":"BLOCKED"}

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--historical-report",type=Path)
    args=parser.parse_args()
    scores=load_scores(args.historical_report) if args.historical_report is not None else None
    print(json.dumps({"status":"V112G_OFFLINE_FUSION_READY",
        "historical_score_catalog_rows":len(scores) if scores is not None else None,
        "historical_report_pin_verified":scores is not None,
        "score_is_live_prediction":False,"actual_predictions_issued":0,
        "live_connections":0,"orders_submitted":0,"production_neon_writes":0,"line_messages_sent":0,
        "model_release":"BLOCKED"},indent=2))

if __name__=="__main__":main()
