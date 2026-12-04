"""V112B: offline event-time intraday OHLCV aggregation.

No provider login, network, database, persistence or trade decisions.
Input is normalized regular-session trade events, not quotes or snapshots.
Closed buckets are time-finalized, NOT certified complete market bars.
"""
from dataclasses import dataclass
from datetime import datetime, date, time, timedelta, timezone
from decimal import Decimal, InvalidOperation

TZ=timezone(timedelta(hours=8))
PERIODS=(1,5,15,60)
LATENESS=timedelta(seconds=10)

def local(t):
    if not isinstance(t,datetime) or t.tzinfo is None or t.utcoffset() is None:
        raise ValueError("AWARE_TIME_REQUIRED")
    return t.astimezone(TZ)

def price(v):
    if isinstance(v,bool):raise ValueError("PRICE")
    try:p=Decimal(str(v))
    except (InvalidOperation,ValueError):raise ValueError("PRICE") from None
    if not p.is_finite() or not Decimal("0")<p<=Decimal("1000000000"):
        raise ValueError("PRICE")
    return p

@dataclass(frozen=True)
class Trade:
    symbol:str
    exchange_time:datetime
    serial:int
    price:Decimal
    size:int

class Bars:
    def __init__(self,symbol,session_date,connected_at):
        if not isinstance(symbol,str) or len(symbol)!=4 or not symbol.isascii() or not symbol.isdigit() or symbol in ("1589","1808"):
            raise ValueError("SYMBOL_SCOPE")
        if type(session_date) is not date or session_date.weekday()>=5:
            raise ValueError("SESSION_CANDIDATE")
        self.symbol=symbol
        self.day=session_date
        self.start=datetime.combine(session_date,time(9),TZ)
        self.end=datetime.combine(session_date,time(13,30),TZ)
        self.connected=local(connected_at)
        if self.connected.date()!=self.day or self.connected>self.end:
            raise ValueError("CONNECTION_SCOPE")
        self.last_serial=None
        self.last_event=None
        self.clock=self.connected
        self.buckets={}
        self.closed=[]
        self.closing_boundary=[]
        self.interrupted=False

    def advance(self,received_at):
        now=local(received_at)
        if now<self.clock:raise ValueError("CLOCK_REGRESSION")
        if now.date()!=self.day:raise ValueError("SESSION_ROLLOVER_REQUIRES_NEW_ENGINE")
        self.clock=now
        watermark=now-LATENESS
        keys=sorted((k for k,v in self.buckets.items() if v["end"]<=watermark),
                    key=lambda k:(self.buckets[k]["end"],k[0],k[1]))
        for k in keys:
            v=self.buckets.pop(k)
            self.closed.append({**v,"status":"TIME_FINALIZED_UNVERIFIED",
                "session_continuity_verified":False})
        return [dict(v) for v in self.closed]

    def interrupt(self):
        # An interrupted stream cannot silently resume into a trusted bar.
        self.interrupted=True

    def ingest(self,trade,received_at):
        if self.interrupted:raise ValueError("STREAM_INTERRUPTED")
        if not isinstance(trade,Trade) or trade.symbol!=self.symbol:
            raise ValueError("TRADE_SCOPE")
        t=local(trade.exchange_time);now=local(received_at)
        if now<self.clock or now.date()!=self.day or t.date()!=self.day:
            raise ValueError("TIME_SCOPE")
        if not self.start<=t<=self.end or t<self.connected-LATENESS:
            raise ValueError("SESSION_SCOPE")
        if not -timedelta(seconds=2)<=now-t<=LATENESS:
            raise ValueError("STALE_OR_FUTURE_TRADE")
        if type(trade.serial) is not int or trade.serial<=0 or type(trade.size) is not int or trade.size<=0:
            raise ValueError("TRADE_FIELDS")
        x=price(trade.price)
        if self.last_serial is not None and (trade.serial<=self.last_serial or t<self.last_event):
            raise ValueError("DUPLICATE_OR_OUT_OF_ORDER")
        # Validate all time boundaries before mutating any bucket.
        targets=[]
        if t<self.end:
            offset=int((t-self.start).total_seconds()//60)
            for period in PERIODS:
                begin=self.start+timedelta(minutes=(offset//period)*period)
                end=min(begin+timedelta(minutes=period),self.end)
                if end<=now-LATENESS:raise ValueError("LATE_FINALIZED_BUCKET")
                targets.append((period,begin,end))
        self.advance(now)
        self.last_serial,self.last_event=trade.serial,t
        if t==self.end:
            # Exact closing-boundary prints are separately preserved until
            # provider auction/odd-lot semantics can be independently verified.
            self.closing_boundary.append({"time":t,"price":x,"size":trade.size,"serial":trade.serial})
            return
        for period,begin,end in targets:
            k=(period,begin)
            if k not in self.buckets:
                self.buckets[k]={"symbol":self.symbol,"period_minutes":period,"start":begin,"end":end,
                    "open":x,"high":x,"low":x,"close":x,"volume_observed_units":0,
                    "trade_count":0,"connected_after_bucket_start":self.connected>begin,
                    "short_session_tail":end-begin<timedelta(minutes=period)}
            v=self.buckets[k]
            v["high"]=max(v["high"],x);v["low"]=min(v["low"],x);v["close"]=x
            v["volume_observed_units"]+=trade.size
            v["trade_count"]+=1

    def snapshot(self):
        return {"symbol":self.symbol,"session_date":self.day.isoformat(),
            "finalized":[dict(v) for v in self.closed],
            "forming":[{**v,"status":"FORMING"} for _,v in sorted(self.buckets.items())],
            "closing_boundary":[dict(v) for v in self.closing_boundary],
            "interrupted":self.interrupted,"empty_bars_synthesized":0,
            "volume_unit_independently_verified":False,"exchange_calendar_verified":False,
            "session_continuity_verified":False,"live_provider_adapter_verified":False,
            "model_release":"BLOCKED","trade_authorized":False}

if __name__=="__main__":
    import json
    print(json.dumps({"status":"V112B_OFFLINE_ENGINE_READY","periods_minutes":PERIODS,
        "late_seconds_limit":10,"closing_boundary_separate":True,
        "live_connections":0,"production_neon_writes":0,"line_messages_sent":0,
        "orders_submitted":0,"model_release":"BLOCKED"},indent=2))
