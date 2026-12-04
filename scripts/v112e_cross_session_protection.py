"""V112E: cross-session protection research using V99's exact stop candidate.

Caller supplies a declared open-entry position, reference calendar, comparable
daily bars and their availability timestamps. No provenance verification, fills,
orders, live connections or persistent state. A stop observation latches review;
the system cannot clear it or assume a position has been sold.
"""
from datetime import date,datetime,time
from decimal import Decimal,localcontext
import json
from scripts import v99_trailing_lifecycle_research as trail
from scripts import v112d_breakout_risk_monitor as d

b=d.b
POLICIES=("fixed_stop","atr3","swing_low")
WARMUP=180

class Protection:
    def __init__(self,calendar,history,entry_date,entry_price,initial_stop,breakout,policy):
        self.cal=tuple(calendar)
        if (not self.cal or any(type(x) is not date or x.weekday()>=5 for x in self.cal)
            or list(self.cal)!=sorted(set(self.cal)) or type(entry_date) is not date
            or entry_date not in self.cal or policy not in POLICIES):
            raise ValueError("CALENDAR_OR_POLICY")
        self.entry_index=self.cal.index(entry_date)
        if self.entry_index<WARMUP or len(history)!=WARMUP:
            raise ValueError("WARMUP")
        self.bars=trail.wave.validate(history)
        if [x.day for x in self.bars]!=[x.isoformat() for x in self.cal[self.entry_index-WARMUP:self.entry_index]]:
            raise ValueError("HISTORY_SCOPE")
        self.entry_price=b.price(entry_price)
        self.stop=b.price(initial_stop)
        self.breakout=b.price(breakout)
        if self.stop>=self.entry_price:raise ValueError("INITIAL_STOP")
        self.policy=policy
        self.peak=self.entry_price
        self.next_index=self.entry_index
        self.last_available=None
        self.review=None
        self.log=[]

    def latch(self,reason,day):
        if self.review is None:self.review={"reason":reason,"date":day.isoformat()}

    def observe_monitor(self,monitor):
        if (not isinstance(monitor,d.Monitor) or self.next_index>=len(self.cal)
            or monitor.plan.session_date!=self.cal[self.next_index]
            or monitor.plan.symbol!=d.a.SYMBOL or not monitor.plan.holding
            or monitor.plan.stop!=self.stop or monitor.plan.breakout!=self.breakout
            or self.next_index<=self.entry_index
            or monitor.plan.reference_date!=self.cal[self.next_index-1]):
            raise ValueError("MONITOR_PLAN_PARITY")
        if monitor.stop_event is not None:
            self.latch("INTRADAY_STOP_OBSERVED",monitor.plan.session_date)

    def settle(self,row,available_at,now,*,comparable_basis_declared):
        if self.review is not None:raise ValueError("MANUAL_REVIEW_LATCHED")
        if self.next_index>=len(self.cal):raise ValueError("CALENDAR_EXHAUSTED")
        day=self.cal[self.next_index]
        try:
            now=b.local(now);available=b.local(available_at)
            if self.last_available is not None and available<self.last_available:
                raise ValueError("AVAILABILITY_ORDER")
            if row["date"]!=day.isoformat():
                raise ValueError("MISSING_OR_WRONG_SESSION")
            if not datetime.combine(day,time(13,30),b.TZ)<=available<=now:
                raise ValueError("DAILY_BAR_NOT_AVAILABLE")
            if comparable_basis_declared is not True:
                raise ValueError("PRICE_BASIS_REVIEW")
            bar=trail.wave.validate([row])[0]
            if self.next_index==self.entry_index and bar.open!=self.entry_price:
                raise ValueError("DECLARED_OPEN_ENTRY_MISMATCH")
            if bar.low<=self.stop:
                self.latch("DAILY_STOP_LEVEL_OBSERVED",day)
                return
            with localcontext() as ctx:
                ctx.prec=34
                peak=max(self.peak,bar.high)
                candidate=trail.candidate(self.policy,self.bars+[bar],peak,WARMUP)
                raised=max(self.stop,candidate) if candidate is not None else self.stop
                raised=b.price(raised)
            self.log.append({"date":day.isoformat(),"active_stop":str(self.stop),
                "next_stop":str(raised),"peak":str(peak),
                "available_at":available.isoformat(),
                "next_session":self.cal[self.next_index+1].isoformat() if self.next_index+1<len(self.cal) else None})
            self.bars.append(bar)
            self.peak=peak;self.stop=raised
            self.next_index+=1;self.last_available=available
        except Exception:
            self.latch("DAILY_INPUT_REVIEW",day)
            raise

    def next_plan(self,now):
        if self.review is not None:raise ValueError("MANUAL_REVIEW_LATCHED")
        if not self.entry_index<self.next_index<len(self.cal):
            raise ValueError("NO_NEXT_SESSION_PLAN")
        now=b.local(now);session=self.cal[self.next_index]
        if now<self.last_available or now.date()>session or now>datetime.combine(session,time(13,30),b.TZ):
            raise ValueError("PLAN_TIME_SCOPE")
        return d.Plan(d.a.SYMBOL,self.cal[self.next_index-1],session,self.breakout,self.stop,True)

    def report(self):
        return {"status":"MANUAL_REVIEW_REQUIRED" if self.review else "DECLARED_POSITION_RESEARCH",
            "policy":self.policy,"stop":str(self.stop),"peak":str(self.peak),
            "settled_sessions":len(self.log),"review":dict(self.review) if self.review else None,
            "history":[dict(x) for x in self.log],"no_fixed_holding_deadline":True,
            "no_intraday_stop_recalculation":True,"stop_only_ratchets_up":True,
            "calendar_verified":False,"corporate_actions_verified":False,
            "daily_source_verified":False,"position_verified":False,"fill_verified":False,
            "persistent_state":False,"trade_authorized":False,"orders_submitted":0,
            "production_neon_writes":0,"line_messages_sent":0,"model_release":"BLOCKED"}

if __name__=="__main__":
    print(json.dumps({"status":"V112E_OFFLINE_PROTECTION_READY","policies":POLICIES,
        "warmup_sessions":WARMUP,"no_fixed_holding_deadline":True,"stop_only_ratchets_up":True,
        "manual_review_latch":True,"live_connections":0,"persistent_state":False,
        "orders_submitted":0,"production_neon_writes":0,"line_messages_sent":0,
        "model_release":"BLOCKED"},indent=2))
