"""V112D: offline breakout and held-position risk monitoring.

Frozen prior-session levels, time-finalized observed bars and accepted trades.
Alerts are unverified observations, not trade instructions or fills.
"""
from dataclasses import dataclass
from datetime import date,datetime,timedelta,timezone
from decimal import Decimal
import json
from scripts import v112c_intraday_stream_bridge as c

b=c.b
a=c.a
MAX_AGE=timedelta(seconds=10)
PERIOD=5

@dataclass(frozen=True)
class Plan:
    symbol:str
    reference_date:date
    session_date:date
    breakout:Decimal
    stop:Decimal
    holding:bool
    def __post_init__(self):
        if self.symbol!=a.SYMBOL or type(self.reference_date) is not date or type(self.session_date) is not date:
            raise ValueError("PLAN_SCOPE")
        if self.reference_date>=self.session_date or self.session_date.weekday()>=5 or type(self.holding) is not bool:
            raise ValueError("PLAN_DATE_OR_STATE")
        object.__setattr__(self,"breakout",b.price(self.breakout))
        object.__setattr__(self,"stop",b.price(self.stop))
        # A previously raised holding stop may legitimately exceed breakout.
        if not self.holding and self.stop>=self.breakout:
            raise ValueError("WATCH_GEOMETRY")

class Monitor:
    def __init__(self,plan):
        if not isinstance(plan,Plan):raise ValueError("PLAN_REQUIRED")
        self.plan=plan
        self.bridge=c.Bridge()
        self.last_trade_time=None
        self.last_price=None
        self.stop_event=None
        self.processed=set()
        self.previous_end=None
        self.previous_close=None
        self.pending=False
        self.confirmed=False
        self.events=[]
        self.state="AWAITING_BASELINE"

    def interrupt(self):
        self.bridge.interrupt()

    def _scope(self,now):
        now=b.local(now)
        if now.date()!=self.plan.session_date or not a.session(now):
            raise ValueError("PLAN_SESSION_SCOPE")
        return now

    def _reset_structure(self):
        self.previous_close=None
        self.pending=False
        self.confirmed=False
        self.state="AWAITING_BASELINE"

    def _bar(self,row):
        if row["start"] in self.processed:return
        self.processed.add(row["start"])
        if self.previous_end!=row["start"]:self._reset_structure()
        self.previous_end=row["end"]
        if row["status"]!="TIME_FINALIZED_UNVERIFIED" or row["connected_after_bucket_start"] or row["short_session_tail"] or row["volume_observed_units"]<=0:
            self._reset_structure()
            return
        close=row["close"]
        level=self.plan.breakout
        event=None
        if close<=level:
            if self.confirmed:event="BREAKOUT_FAILED_CANDIDATE"
            elif self.pending:event="BREAKOUT_REJECTED_BEFORE_CONFIRMATION"
            self.pending=False
            self.confirmed=False
            self.state="BELOW_BREAKOUT"
        elif self.confirmed:
            self.state="ABOVE_CONFIRMED_BREAKOUT"
        elif self.pending:
            self.pending=False
            self.confirmed=True
            self.state="ABOVE_CONFIRMED_BREAKOUT"
            event="BREAKOUT_CONFIRMED_CANDIDATE"
        elif self.previous_close is not None and self.previous_close<=level:
            self.pending=True
            self.state="AWAITING_SECOND_CLOSE"
            event="BREAKOUT_FIRST_CLOSE_CANDIDATE"
        else:
            # Already above the line on the first observed bar is not a
            # witnessed crossing.
            self.state="ABOVE_WITHOUT_OBSERVED_CROSS"
        self.previous_close=close
        if event:
            self.events.append({"type":event,"bar_end":row["end"].isoformat(),
                "observed_close":str(close),"breakout":str(level),
                "status":"OBSERVATION_UNVERIFIED"})

    def _drain(self):
        if self.bridge.bars is None:return
        rows=sorted((r for r in self.bridge.bars.closed if r["period_minutes"]==PERIOD),key=lambda r:r["start"])
        for row in rows:self._bar(row)

    def receive(self,raw,now):
        if self.bridge.failed:raise ValueError("MONITOR_INTERRUPTED")
        try:
            now=self._scope(now)
            before=self.bridge.observed_trades
            request=self.bridge.receive(raw,now)
            if self.bridge.observed_trades>before:
                data=json.loads(raw)["data"]
                self.last_trade_time=datetime(1970,1,1,tzinfo=timezone.utc)+timedelta(microseconds=data["time"])
                self.last_price=b.price(data["price"])
                if self.plan.holding and self.stop_event is None and self.last_price<=self.plan.stop:
                    self.stop_event={"type":"STOP_LEVEL_OBSERVED","exchange_time":self.last_trade_time.isoformat(),
                        "observed_price":str(self.last_price),"frozen_stop":str(self.plan.stop),
                        "fill_verified":False,"status":"OBSERVATION_UNVERIFIED"}
            self._drain()
            return request
        except Exception:
            self.interrupt()
            raise

    def advance(self,now):
        if self.bridge.failed:raise ValueError("MONITOR_INTERRUPTED")
        try:
            self.bridge.advance(self._scope(now))
            self._drain()
        except Exception:
            self.interrupt()
            raise

    def snapshot(self,now):
        now=b.local(now)
        fresh=(not self.bridge.failed and now.date()==self.plan.session_date and a.session(now)
            and self.last_trade_time is not None and self.bridge.clock is not None
            and now>=self.bridge.clock and -timedelta(seconds=2)<=now-self.last_trade_time<=MAX_AGE)
        # A missing finalized 5-minute bucket cannot preserve a confirmed
        # structure into a later interval. During the lateness allowance
        # the next interval is still forming, not a missing finalized bar.
        stale_structure=(self.previous_end is None or
            now-b.LATENESS>=self.previous_end+timedelta(minutes=PERIOD))
        return {"status":"FRESH_OBSERVATION_UNVERIFIED" if fresh else "OBSERVATION_UNAVAILABLE",
            "breakout_state":self.state if fresh and not stale_structure else "UNAVAILABLE",
            "last_observed_price":str(self.last_price) if self.last_price is not None else None,
            "last_price_is_current_candidate":fresh,
            "breakout_events_history":[dict(r) for r in self.events],
            "stop_event_history":dict(self.stop_event) if self.stop_event is not None else None,
            "stop_level_observed_latched":self.stop_event is not None,
            "stop_alert_current":fresh and self.stop_event is not None,
            "holding_declared":self.plan.holding,"frozen_stop":str(self.plan.stop),
            "intraday_stop_recalculated":False,"position_verified":False,
            "reference_date":self.plan.reference_date.isoformat(),
            "reference_levels_verified":False,"full_bar_completeness_verified":False,
            "live_provider_verified":False,"trade_authorized":False,
            "orders_submitted":0,"production_neon_writes":0,"line_messages_sent":0,
            "model_release":"BLOCKED"}

if __name__=="__main__":
    print(json.dumps({"status":"V112D_OFFLINE_MONITOR_READY","breakout_confirmation_minutes":10,
        "frozen_daily_stop":True,"live_connections":0,"orders_submitted":0,
        "production_neon_writes":0,"line_messages_sent":0,"model_release":"BLOCKED"},indent=2))
