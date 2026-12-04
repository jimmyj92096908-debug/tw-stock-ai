"""V112I: bounded one-symbol real-feed research bridge, separate from demo GUI.

Read-only transport. No automatic reconnect until first real-feed evidence,
no orders, live AI scores, persistence, paid-plan changes or fake stop levels.
"""
import argparse
from collections import Counter
from datetime import datetime,timedelta,timezone
import json
import ssl
import time
from scripts import v112c_intraday_stream_bridge as c

a=c.a;b=c.b
DURATIONS=(90,480)
MESSAGE_CAP=20000
AUTH_CAP=15
SILENCE_CAP=40

def report(bridge,reason,attempts,seconds,*,simulated):
    q=bridge.snapshot()
    bars=q["bars"]
    finalized=Counter(str(r["period_minutes"]) for r in bars["finalized"]) if bars else Counter()
    observed=q["observed_trades"]
    success=(reason in ("DURATION_COMPLETE","MESSAGE_CAP") and q["authenticated"]
        and q["subscription_acknowledged"] and not bridge.failed and observed>=3
        and finalized["1"]>=1 and observed==q["probe_fresh_trades"])
    return {"status":("V112I_SYNTHETIC_PIPELINE_PASS" if simulated else "V112I_LIVE_BAR_OBSERVATION_PASS")
        if success else "V112I_REVIEW_REQUIRED",
        "source":"Fugle","symbol":a.SYMBOL,"channel":"trades","simulated_transport":simulated,
        "connection_attempts":attempts,"automatic_reconnects":0,"max_subscriptions":1,
        "duration_seconds_cap":seconds,"message_cap":MESSAGE_CAP,"stop_reason":reason,
        "authenticated":q["authenticated"],"subscription_acknowledged":q["subscription_acknowledged"],
        "accepted_trades":observed,"probe_fresh_trades":q["probe_fresh_trades"],
        "message_counts":dict(bridge.probe.counts),"provider_error_code":bridge.probe.error_code,
        "last_historical_observed_price":str(bridge.probe.last_price) if bridge.probe.last_price is not None else None,
        "last_price_current_after_disconnect":False,
        "max_observed_timestamp_age_seconds":max(bridge.probe.delays,default=None),
        "finalized_observed_bars":dict(finalized),"observed_anomaly_candidates":len(q["anomaly_candidates"]),
        "full_session_continuity_verified":False,"volume_unit_independently_verified":False,
        "exchange_calendar_verified":False,"account_plan_independently_verified":False,
        "live_bar_observation_pass":success and not simulated,
        "raw_ticks_persisted":0,"actual_predictions_issued":0,"orders_submitted":0,
        "production_neon_writes":0,"line_messages_sent":0,"trade_authorized":False,"model_release":"BLOCKED"}

def run(key,transport,*,seconds=90,clock=lambda:datetime.now(timezone.utc),
        monotonic=time.monotonic,simulated=True,on_observation=None,
        should_stop=None,on_disconnecting=None):
    if seconds not in DURATIONS or type(simulated) is not bool:raise ValueError("PROBE_BUDGET")
    if not isinstance(key,str) or not key.strip():raise ValueError("KEY_REQUIRED")
    bridge=c.Bridge();attempts=0;socket=None;reason="DURATION_COMPLETE"
    if not a.session(clock()):return report(bridge,"OUTSIDE_SESSION_CANDIDATE",0,seconds,simulated=simulated)
    if should_stop is not None and should_stop():
        return report(bridge,"USER_STOP",0,seconds,simulated=simulated)
    try:
        attempts=1
        socket=transport.create_connection(a.URL,timeout=2,
            sslopt={"cert_reqs":ssl.CERT_REQUIRED,"check_hostname":True},
            http_no_proxy=["api.fugle.tw"],redirect_limit=0)
        socket.send(json.dumps({"event":"auth","data":{"apikey":key}}))
        del key
        start=monotonic();last=start;received=0
        while monotonic()-start<seconds and received<MESSAGE_CAP:
            if should_stop is not None and should_stop():
                reason="USER_STOP";break
            now=clock()
            if not a.session(now):
                reason="SESSION_BOUNDARY";break
            if not bridge.probe.subscription and monotonic()-start>=AUTH_CAP:
                reason="AUTH_OR_SUBSCRIBE_TIMEOUT";break
            try:raw=socket.recv()
            except transport.WebSocketTimeoutException:
                now=clock()
                if not a.session(now):
                    reason="SESSION_BOUNDARY";break
                bridge.advance(now)
                if on_observation is not None:on_observation(bridge,now)
                if monotonic()-last>=SILENCE_CAP:
                    reason="MESSAGE_TIMEOUT";break
                continue
            if should_stop is not None and should_stop():
                reason="USER_STOP";break
            if not raw:
                reason="CONNECTION_CLOSED";break
            now=clock()
            if not a.session(now):
                reason="SESSION_BOUNDARY";break
            if monotonic()-start>=seconds:break
            received+=1;last=monotonic()
            request=bridge.receive(raw,now)
            if request is not None:socket.send(json.dumps(request))
            if on_observation is not None:on_observation(bridge,now)
        if received>=MESSAGE_CAP:reason="MESSAGE_CAP"
    except KeyboardInterrupt:
        reason="USER_STOP"
    except Exception:
        # Never print raw frames, authentication material or exception text.
        reason="PROVIDER_ERROR" if bridge.probe.error_code is not None else "TRANSPORT_OR_SCHEMA_REVIEW"
    finally:
        if on_disconnecting is not None:
            try:on_disconnecting(reason)
            except Exception:reason="OBSERVER_REVIEW"
        if socket is not None:
            try:socket.close(timeout=2)
            except Exception:reason="CLOSE_REVIEW"
    result=report(bridge,reason,attempts,seconds,simulated=simulated)
    bridge.interrupt()
    return result

def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--live",action="store_true")
    ap.add_argument("--confirm-free-plan",action="store_true")
    ap.add_argument("--seconds",type=int,choices=DURATIONS,default=90)
    x=ap.parse_args()
    if not x.live:
        print(json.dumps({"status":"V112I_OFFLINE_BRIDGE_READY","live_connections":0,
            "allowed_seconds":DURATIONS,"max_subscriptions":1,"automatic_reconnects":0,
            "orders_submitted":0,"production_neon_writes":0,"line_messages_sent":0,
            "model_release":"BLOCKED"},indent=2));return
    if not x.confirm_free_plan:raise SystemExit("Confirm existing free account and no other active connection")
    if not a.session(datetime.now(timezone.utc)):
        print(json.dumps(report(c.Bridge(),"OUTSIDE_SESSION_CANDIDATE",0,x.seconds,simulated=False),indent=2))
        return
    try:import websocket
    except ImportError:raise SystemExit("Optional websocket-client package missing; no connection attempted")
    if not callable(getattr(websocket,"create_connection",None)) or not callable(getattr(websocket,"enableTrace",None)):
        raise SystemExit("Unexpected websocket package; no connection attempted")
    websocket.enableTrace(False)
    key=a.ask_key()
    if not key or not key.strip():raise SystemExit("Cancelled")
    try:r=run(key,websocket,seconds=x.seconds,simulated=False)
    finally:del key
    print(json.dumps(r,ensure_ascii=False,indent=2,allow_nan=False))

if __name__=="__main__":main()
