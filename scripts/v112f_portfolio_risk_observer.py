"""V112F: declared-position portfolio risk observer (offline, long-only).

No orders, fills, account queries, external data, or persistent state.
All prices, holdings, available cash and limits are caller declarations.
Stop-distance exposure is not a guaranteed maximum loss.
"""
from dataclasses import dataclass
from datetime import datetime,timedelta
from decimal import Decimal,InvalidOperation,localcontext
import json
from scripts import v112e_cross_session_protection as e

b=e.b
D=Decimal
MAX_POSITIONS=100
MAX_AGE=timedelta(seconds=10)

def number(x,*,upper=D("1e15")):
    if isinstance(x,bool):raise ValueError("NUMBER")
    try:v=D(str(x))
    except (InvalidOperation,ValueError,TypeError):raise ValueError("NUMBER") from None
    if not v.is_finite() or not 0<=v<=upper:raise ValueError("NUMBER")
    return v

def symbol(x):
    if not isinstance(x,str) or len(x)!=4 or not x.isascii() or not x.isdigit() or x in ("1589","1808"):
        raise ValueError("SYMBOL_SCOPE")
    return x

@dataclass(frozen=True)
class Position:
    symbol:str
    shares:int
    total_cost:Decimal
    stop:Decimal
    def __post_init__(self):
        symbol(self.symbol)
        if type(self.shares) is not int or not 0<self.shares<=1000000000:raise ValueError("SHARES")
        cost=number(self.total_cost)
        if cost<=0:raise ValueError("COST")
        object.__setattr__(self,"total_cost",cost)
        object.__setattr__(self,"stop",b.price(self.stop))

@dataclass(frozen=True)
class Mark:
    symbol:str
    price:Decimal
    exchange_time:datetime
    received_at:datetime
    stop_observed:bool=False
    frozen_stop:Decimal|None=None
    def __post_init__(self):
        symbol(self.symbol)
        object.__setattr__(self,"price",b.price(self.price))
        object.__setattr__(self,"exchange_time",b.local(self.exchange_time))
        object.__setattr__(self,"received_at",b.local(self.received_at))
        if type(self.stop_observed) is not bool:raise ValueError("STOP_FLAG")
        if self.frozen_stop is not None:object.__setattr__(self,"frozen_stop",b.price(self.frozen_stop))
        if not -timedelta(seconds=2)<=self.received_at-self.exchange_time<=MAX_AGE:
            raise ValueError("MARK_TIMESTAMP")
        if not e.d.a.session(self.exchange_time) or not e.d.a.session(self.received_at) or self.exchange_time.date()!=self.received_at.date():
            raise ValueError("MARK_SESSION")

@dataclass(frozen=True)
class Limits:
    single_weight:Decimal
    invested_weight:Decimal
    stop_distance_weight:Decimal
    def __post_init__(self):
        for name in ("single_weight","invested_weight","stop_distance_weight"):
            v=number(getattr(self,name),upper=D(1))
            if v<=0:raise ValueError("LIMIT")
            object.__setattr__(self,name,v)
        if self.single_weight>self.invested_weight:raise ValueError("LIMIT_GEOMETRY")

def from_monitor(monitor,now):
    """Use an already observed V112D mark, never a snapshot/trial print."""
    if not isinstance(monitor,e.d.Monitor) or not monitor.plan.holding:
        raise ValueError("HOLDING_MONITOR_REQUIRED")
    q=monitor.snapshot(now)
    if not q["last_price_is_current_candidate"]:raise ValueError("MONITOR_MARK_UNAVAILABLE")
    return Mark(monitor.plan.symbol,monitor.last_price,monitor.last_trade_time,
        monitor.bridge.clock,monitor.stop_event is not None,monitor.plan.stop)

def assess(positions,cash,marks,limits,now):
    with localcontext() as ctx:
        ctx.prec=34
        return _assess(positions,cash,marks,limits,b.local(now))

def _assess(positions,cash,marks,limits,now):
    positions=list(positions);marks=list(marks)
    if len(positions)>MAX_POSITIONS or not all(isinstance(x,Position) for x in positions):
        raise ValueError("POSITION_SCOPE")
    if not isinstance(limits,Limits) or not all(isinstance(x,Mark) for x in marks):raise ValueError("INPUT_SCOPE")
    cash=number(cash)
    ids={x.symbol for x in positions}
    lookup={x.symbol:x for x in marks}
    if len(ids)!=len(positions) or len(lookup)!=len(marks) or set(lookup)-ids:
        raise ValueError("DUPLICATE_OR_UNEXPECTED_SYMBOL")
    rows=[];unknown=[]
    for p in sorted(positions,key=lambda x:x.symbol):
        m=lookup.get(p.symbol)
        if m is not None and m.frozen_stop is not None and m.frozen_stop!=p.stop:
            raise ValueError("MONITOR_STOP_PARITY")
        usable=(m is not None and m.received_at<=now and m.exchange_time.date()==now.date()
            and e.d.a.session(now) and -timedelta(seconds=2)<=now-m.exchange_time<=MAX_AGE)
        if not usable:
            unknown.append(p.symbol)
            rows.append({"symbol":p.symbol,"shares":p.shares,"total_cost":str(p.total_cost),
                "frozen_stop":str(p.stop),"status":"MARK_UNAVAILABLE","market_value":None,
                "unrealized_gross_pnl":None,"stop_distance_exposure":None,
                "stop_observation_declared":m.stop_observed if m is not None else None})
            continue
        value=m.price*p.shares
        distance=max(D(0),m.price-p.stop)*p.shares
        rows.append({"symbol":p.symbol,"shares":p.shares,"total_cost":str(p.total_cost),
            "frozen_stop":str(p.stop),"mark":str(m.price),"market_value":str(value),
            "unrealized_gross_pnl":str(value-p.total_cost),
            "stop_distance_exposure":str(distance),
            "stop_observation_declared":m.stop_observed,
            "status":"STOP_REVIEW_REQUIRED" if m.stop_observed or m.price<=p.stop else "OBSERVED_MARK_UNVERIFIED"})
    total_cost=sum((p.total_cost for p in positions),D(0))
    result={"status":"INCOMPLETE_MARKS" if unknown else "DECLARED_PORTFOLIO_OBSERVATION",
        "cash_declared":str(cash),"total_cost":str(total_cost),"positions":rows,"unknown_symbols":unknown,
        "equity":None,"invested_value":None,"unrealized_gross_pnl":None,"invested_weight":None,
        "stop_distance_weight":None,"limit_breaches":None,"review_required":True,
        "position_verified":False,"cash_verified":False,"live_provider_verified":False,
        "mark_completeness_verified":False,"stop_distance_is_maximum_loss":False,
        "fees_tax_slippage_included":False,"portfolio_returns_verified":False,
        "orders_submitted":0,"production_neon_writes":0,"line_messages_sent":0,
        "trade_authorized":False,"model_release":"BLOCKED"}
    if unknown:return result
    invested=sum((D(r["market_value"]) for r in rows),D(0))
    equity=cash+invested
    if equity<=0:raise ValueError("NONPOSITIVE_EQUITY")
    distance=sum((D(r["stop_distance_exposure"]) for r in rows),D(0))
    breaches=[]
    for r in rows:
        weight=D(r["market_value"])/equity
        r["weight"]=str(weight)
        if weight>limits.single_weight:breaches.append({"type":"SINGLE_WEIGHT","symbol":r["symbol"]})
        if r["status"]=="STOP_REVIEW_REQUIRED":breaches.append({"type":"STOP_REVIEW","symbol":r["symbol"]})
    if invested/equity>limits.invested_weight:breaches.append({"type":"INVESTED_WEIGHT"})
    if distance/equity>limits.stop_distance_weight:breaches.append({"type":"STOP_DISTANCE_WEIGHT"})
    result.update(equity=str(equity),invested_value=str(invested),
        unrealized_gross_pnl=str(invested-total_cost),invested_weight=str(invested/equity),
        stop_distance_weight=str(distance/equity),limit_breaches=breaches,
        review_required=bool(breaches))
    return result

if __name__=="__main__":
    print(json.dumps({"status":"V112F_OFFLINE_PORTFOLIO_OBSERVER_READY",
        "position_cap":MAX_POSITIONS,"missing_marks_not_imputed":True,
        "stop_distance_is_maximum_loss":False,"live_connections":0,"persistent_state":False,
        "orders_submitted":0,"production_neon_writes":0,"line_messages_sent":0,
        "model_release":"BLOCKED"},indent=2))
