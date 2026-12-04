"""V112A bounded, read-only Fugle equity trade-stream probe.

No orders, subscription purchase, database, LINE, raw tick persistence or model
release. Offline tests do not connect. The live probe uses one socket, one
explicit 2330 trades subscription and no automatic retries.
"""
import argparse
from collections import Counter
from datetime import datetime, timedelta, timezone, time as tod
import json
import math
import ssl
import time

URL="wss://api.fugle.tw/marketdata/v1.0/stock/streaming"
TZ=timezone(timedelta(hours=8))
SYMBOL="2330"
MAX_SECONDS=90
MAX_MESSAGES=20000
MAX_FRAME=65536

def session(now):
    local=now.astimezone(TZ)
    return local.weekday()<5 and tod(9)<=local.time()<=tod(13,30)

def positive_int(x):
    return type(x) is int and x>0

class Probe:
    def __init__(self,symbol=SYMBOL,exchange="TWSE",market="TSE"):
        if (not isinstance(symbol,str) or len(symbol)!=4 or not symbol.isascii() or not symbol.isdigit()
            or symbol in ("1589","1808") or (exchange,market) not in (("TWSE","TSE"),("TPEx","OTC"))):
            raise ValueError("PROBE_IDENTITY_SCOPE")
        self.symbol,self.exchange,self.market=symbol,exchange,market
        self.auth=False
        self.subscription=None
        self.last_serial=None
        self.last_time=None
        self.delays=[]
        self.counts=Counter()
        self.last_price=None
        self.error_code=None
    def receive(self,raw,now):
        if not isinstance(raw,str) or len(raw.encode("utf-8"))>MAX_FRAME:
            raise ValueError("FRAME_SCOPE")
        z=json.loads(raw)
        if not isinstance(z,dict):raise ValueError("MESSAGE_SCOPE")
        event=z.get("event")
        data=z.get("data")
        if event=="error":
            self.error_code=z.get("code") if type(z.get("code")) is int else None
            raise ValueError("PROVIDER_ERROR")
        if event=="authenticated":
            if self.auth:raise ValueError("DUPLICATE_AUTH")
            self.auth=True
            return {"event":"subscribe","data":{"channel":"trades","symbol":self.symbol}}
        if event=="subscribed":
            if not self.auth or self.subscription is not None or not isinstance(data,dict):
                raise ValueError("SUBSCRIPTION_STATE")
            if data.get("symbol")!=self.symbol or data.get("channel")!="trades" or not isinstance(data.get("id"),str) or not data["id"]:
                raise ValueError("SUBSCRIPTION_SCOPE")
            self.subscription=data["id"]
            return None
        if event in ("heartbeat","pong","connected"):
            self.counts[event]+=1
            return None
        if event not in ("snapshot","data"):
            raise ValueError("UNKNOWN_EVENT")
        if not self.auth or self.subscription is None or z.get("id")!=self.subscription or z.get("channel")!="trades":
            raise ValueError("DATA_SUBSCRIPTION")
        if not isinstance(data,dict) or data.get("symbol")!=self.symbol or data.get("type")!="EQUITY" or data.get("exchange")!=self.exchange or data.get("market")!=self.market:
            raise ValueError("DATA_SCOPE")
        if event=="snapshot":
            self.counts["snapshot_not_live"]+=1
            return None
        for flag in ("isTrial","isDelayedOpen","isDelayedClose","isLimitDownHalt","isLimitUpHalt"):
            if flag in data and type(data[flag]) is not bool:raise ValueError("FLAG_SCOPE")
        if any(data.get(flag,False) for flag in ("isTrial","isDelayedOpen","isDelayedClose","isLimitDownHalt","isLimitUpHalt")):
            self.counts["nontrade_message"]+=1
            return None
        stamp,serial,price,size,volume=(data.get(k) for k in ("time","serial","price","size","volume"))
        if not (positive_int(stamp) and positive_int(serial) and type(price) in (int,float) and math.isfinite(price) and price>0
            and positive_int(size) and positive_int(volume) and volume>=size):
            self.counts["nontrade_or_schema_review"]+=1
            return None
        try:exchange_time=datetime.fromtimestamp(stamp/1000000,timezone.utc)
        except (OverflowError,OSError,ValueError):
            self.counts["timestamp_review"]+=1
            return None
        lag=(now-exchange_time).total_seconds()
        if not session(exchange_time) or not session(now) or exchange_time.astimezone(TZ).date()!=now.astimezone(TZ).date() or not -2<=lag<=10:
            self.counts["stale_or_clock_review"]+=1
            return None
        if self.last_serial is not None and (serial<=self.last_serial or stamp<self.last_time):
            self.counts["duplicate_or_out_of_order"]+=1
            return None
        self.last_serial,self.last_time=serial,stamp
        self.last_price=price
        self.delays.append(lag)
        self.counts["fresh_trade"]+=1
        return None
    def report(self,stop):
        ok=(stop=="PROBE_BUDGET_COMPLETE" and self.auth and self.subscription is not None
            and len(self.delays)>=3 and not any(self.counts[k] for k in ("stale_or_clock_review","duplicate_or_out_of_order","timestamp_review","nontrade_or_schema_review")))
        return {"status":"V112A_FRESH_TRADES_OBSERVED" if ok else "V112A_REVIEW_REQUIRED",
            "source":"Fugle","symbol":self.symbol,"channel":"trades","authenticated":self.auth,
            "subscription_acknowledged":self.subscription is not None,"stop_reason":stop,
            "provider_error_code":self.error_code,"counts":dict(self.counts),
            "last_fresh_price":self.last_price,"observed_timestamp_age_seconds_max":max(self.delays,default=None),
            "observed_timestamp_age_seconds_min":min(self.delays,default=None),
            "probe_seconds_cap":MAX_SECONDS,"max_subscriptions":1,"automatic_retries":0,
            "exchange_calendar_verified":False,"clock_independently_verified":False,
            "full_session_continuity_verified":False,"full_market_coverage_verified":False,
            "account_plan_independently_verified":False,"raw_ticks_persisted":0,"approved_training_rows":0,
            "production_neon_writes":0,"line_messages_sent":0,"orders_submitted":0,
            "trade_authorized":False,"model_release":"BLOCKED"}

def live(key,ws_module,*,clock=lambda:datetime.now(timezone.utc),monotonic=time.monotonic):
    state=Probe();socket=None;stop="PROBE_BUDGET_COMPLETE"
    if not session(clock()):return state.report("OUTSIDE_REGULAR_SESSION_CANDIDATE")
    try:
        socket=ws_module.create_connection(URL,timeout=5,
            sslopt={"cert_reqs":ssl.CERT_REQUIRED,"check_hostname":True},
            http_no_proxy=["api.fugle.tw"],redirect_limit=0)
        socket.send(json.dumps({"event":"auth","data":{"apikey":key}}))
        del key
        start=monotonic();last=start;received=0
        while monotonic()-start<MAX_SECONDS and received<MAX_MESSAGES:
            if not session(clock()):
                stop="SESSION_BOUNDARY";break
            try:raw=socket.recv()
            except ws_module.WebSocketTimeoutException:
                if monotonic()-last>40:
                    stop="MESSAGE_TIMEOUT";break
                continue
            if not raw:
                stop="CONNECTION_CLOSED";break
            last=monotonic();received+=1
            request=state.receive(raw,clock())
            if request is not None:socket.send(json.dumps(request))
        if received>=MAX_MESSAGES:stop="MESSAGE_BUDGET_COMPLETE"
    except KeyboardInterrupt:
        stop="USER_STOP"
    except Exception as exc:
        # Never print provider frames, traceback, exception message or credentials.
        stop="PROVIDER_ERROR" if state.error_code is not None else "TRANSPORT_OR_SCHEMA_REVIEW"
    finally:
        if socket is not None:
            try:socket.close(timeout=2)
            except Exception:pass
    return state.report(stop)

def ask_key():
    import tkinter as tk
    from tkinter import simpledialog
    root=tk.Tk();root.withdraw()
    try:return simpledialog.askstring("V112A market data only","Fugle market-data API key",show="*",parent=root)
    finally:root.destroy()

def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--live",action="store_true")
    ap.add_argument("--confirm-free-plan",action="store_true")
    x=ap.parse_args()
    if not x.live:
        print(json.dumps({"status":"V112A_OFFLINE_READY","live_connection_attempts":0,
            "source":"Fugle","symbol":SYMBOL,"model_release":"BLOCKED"},indent=2));return
    if not x.confirm_free_plan:raise SystemExit("Confirm existing free market-data plan before live test")
    if not session(datetime.now(timezone.utc)):
        print(json.dumps(Probe().report("OUTSIDE_REGULAR_SESSION_CANDIDATE"),indent=2));return
    try:import websocket
    except ImportError:raise SystemExit("Missing optional websocket-client dependency")
    if not hasattr(websocket,"create_connection"):raise SystemExit("Unexpected websocket package")
    key=ask_key()
    if not key or not key.strip():raise SystemExit("Cancelled")
    try:r=live(key,websocket)
    finally:del key
    print(json.dumps(r,ensure_ascii=False,indent=2,allow_nan=False))

if __name__=="__main__":main()
