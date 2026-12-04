"""V112L: offline reconnect lifecycle for the V112K router.

This is a transport-independent state machine, not a real socket driver.
Only confirmed-closed, acknowledged connections can retry transient losses.
Every new generation starts with a new router; no bars or serials are merged.
"""
from copy import deepcopy
from datetime import timedelta
import json
from scripts import v112k_multi_symbol_stream_router as k

b=k.b;a=k.a
BACKOFF=(5,15,30)
BUDGET_SECONDS=480
RETRYABLE=("CONNECTION_CLOSED","MESSAGE_TIMEOUT")

class Recovery:
    def __init__(self,watch,now):
        self.watch=tuple(tuple(x) for x in watch)
        k.Router(self.watch)  # Validate immutable roster before any attempt.
        self.started=b.local(now)
        self.clock=self.started
        self.deadline=self.started+timedelta(seconds=BUDGET_SECONDS)
        self.generation=0
        self.router=None
        self.state="READY" if a.session(self.started) else "TERMINAL"
        self.reason=None if self.state=="READY" else "OUTSIDE_SESSION"
        self.not_before=self.started
        self.history=[]
        self.close_required=False

    def _valid_time(self,now):
        now=b.local(now)
        if now<self.clock:raise ValueError("CLOCK_REGRESSION")
        return now

    def _within(self,now):
        return now.date()==self.started.date() and a.session(now) and now<self.deadline

    def _retire(self,reason,now,closed):
        if self.router is not None:
            self.router.interrupt(reason)
            q=self.router.snapshot(now)
            self.history.append({"generation":self.generation,"ended_at":now.isoformat(),
                "reason":reason,"socket_closed_declared":closed,
                "symbols":{s:{"accepted_trades":r["accepted_trades"],
                    "historical_price":r["historical_price"],
                    "latest_finalized_bars":r["latest_finalized_bars"]}
                    for s,r in q["symbols"].items()}})
            self.router=None
            self.close_required=not closed

    def _terminal(self,reason,now,closed=False):
        self._retire(reason,now,closed)
        self.state="TERMINAL";self.reason=reason;self.clock=now

    def _time_gate(self,now):
        if self.state=="TERMINAL":raise ValueError("TERMINAL")
        try:now=self._valid_time(now)
        except (TypeError,ValueError):
            self._terminal("CLOCK_REVIEW",self.clock)
            raise
        if not self._within(now):
            self._terminal("SESSION_OR_BUDGET_END",now)
            raise ValueError("SESSION_OR_BUDGET_END")
        self.clock=now
        return now

    def open_attempt(self,now):
        now=self._time_gate(now)
        if self.state not in ("READY","BACKOFF") or self.close_required:
            raise ValueError("ATTEMPT_STATE")
        if now<self.not_before:raise ValueError("BACKOFF_NOT_ELAPSED")
        if self.generation>=1+len(BACKOFF):
            self._terminal("RETRY_BUDGET_EXHAUSTED",now)
            raise ValueError("RETRY_BUDGET_EXHAUSTED")
        self.generation+=1
        self.router=k.Router(self.watch)
        self.state="ACTIVE";self.reason=None;self.close_required=True
        return self.generation

    def _active(self,generation,now):
        if self.state!="ACTIVE" or type(generation) is not int or generation!=self.generation:
            raise ValueError("GENERATION_SCOPE")
        return self._time_gate(now)

    def receive(self,generation,raw,now):
        now=self._active(generation,now)
        try:return self.router.receive(raw,now)
        except Exception:
            self._terminal("PROVIDER_OR_ROUTING_REVIEW",now)
            raise

    def advance(self,generation,now):
        now=self._active(generation,now)
        try:self.router.advance(now)
        except Exception:
            self._terminal("CLOCK_OR_BAR_REVIEW",now)
            raise

    def disconnect(self,generation,reason,now,*,socket_closed_declared):
        if type(socket_closed_declared) is not bool or not isinstance(reason,str):
            raise ValueError("DISCONNECT_SCOPE")
        if self.state!="ACTIVE" or type(generation) is not int or generation!=self.generation:
            raise ValueError("GENERATION_SCOPE")
        try:now=self._valid_time(now)
        except (TypeError,ValueError):
            self._terminal("CLOCK_REVIEW",self.clock)
            raise
        if reason not in (*RETRYABLE,"PROVIDER_ERROR","TRANSPORT_OR_SCHEMA_REVIEW","AUTH_OR_SUBSCRIBE_TIMEOUT","USER_STOP","SESSION_BOUNDARY","DURATION_COMPLETE","MESSAGE_CAP","CLOSE_REVIEW"):
            reason="UNCLASSIFIED_DISCONNECT"
        acknowledged=self.router.auth and self.router.ack and not self.router.failed
        self._retire(reason,now,socket_closed_declared)
        self.clock=now;self.reason=reason
        if not socket_closed_declared:
            self.state="TERMINAL";self.reason="CLOSE_NOT_CONFIRMED"
        elif not self._within(now):
            self.state="TERMINAL";self.reason="SESSION_OR_BUDGET_END"
        elif not acknowledged or reason not in RETRYABLE:
            self.state="TERMINAL"
        elif self.generation>len(BACKOFF):
            self.state="TERMINAL";self.reason="RETRY_BUDGET_EXHAUSTED"
        else:
            self.not_before=now+timedelta(seconds=BACKOFF[self.generation-1])
            if not self._within(self.not_before):
                self.state="TERMINAL";self.reason="SESSION_OR_BUDGET_END"
            else:self.state="BACKOFF"

    def stop(self,now):
        now=self._valid_time(now)
        if self.state!="TERMINAL":self._terminal("USER_STOP",now)

    def snapshot(self,now):
        now=self._valid_time(now)
        q=self.router.snapshot(now) if self.router is not None and self._within(now) else None
        return {"status":"V112L_OFFLINE_RECOVERY_OBSERVATION","state":self.state,
            "reason":self.reason,"generation":self.generation,
            "logical_attempts":self.generation,"logical_reconnects":max(0,self.generation-1),
            "max_reconnects":len(BACKOFF),"backoff_seconds":list(BACKOFF),
            "next_attempt_not_before":self.not_before.isoformat() if self.state=="BACKOFF" else None,
            "socket_close_confirmation_required":self.close_required,
            "active_segment":q,"retired_segments":deepcopy(self.history),
            "current_prices_available":bool(q and q["all_prices_current_candidates"]),
            "within_session_budget":self._within(now),
            "segments_merged":False,"missing_ticks_imputed":False,
            "full_session_continuity_verified":False,"live_provider_verified":False,
            "live_connections":0,"actual_predictions_issued":0,"orders_submitted":0,
            "production_neon_writes":0,"line_messages_sent":0,"trade_authorized":False,
            "model_release":"BLOCKED"}

if __name__=="__main__":
    print(json.dumps({"status":"V112L_OFFLINE_RECOVERY_READY",
        "max_reconnects":len(BACKOFF),"backoff_seconds":BACKOFF,"duration_seconds_cap":BUDGET_SECONDS,
        "subscription_cap":k.MAX_SUBSCRIPTIONS,"logical_connection_cap":1,
        "new_segment_per_attempt":True,"missing_ticks_imputed":False,
        "requires_previous_socket_closed":True,"live_connections":0,
        "actual_predictions_issued":0,"orders_submitted":0,"production_neon_writes":0,
        "line_messages_sent":0,"model_release":"BLOCKED"},indent=2))
