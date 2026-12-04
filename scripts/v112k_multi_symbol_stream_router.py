"""V112K: offline multi-symbol subscription router.

One logical socket, one immutable trades subscription batch, at most five
declared equity identities. No network, retries, dynamic subscriptions or
account-plan changes. A malformed or unknown frame fails the whole stream.
"""
import json
from scripts import v112c_intraday_stream_bridge as c
from scripts import v112j_live_quote_console as j

a=c.a;b=c.b
MAX_SUBSCRIPTIONS=5
MARKETS={"twse":("TWSE","TSE"),"tpex":("TPEx","OTC")}

class Router:
    def __init__(self,watch):
        if not isinstance(watch,(list,tuple)) or not 1<=len(watch)<=MAX_SUBSCRIPTIONS:
            raise ValueError("SUBSCRIPTION_BUDGET")
        self.children={}
        for item in watch:
            if not isinstance(item,(list,tuple)) or len(item)!=2:
                raise ValueError("WATCH_SCOPE")
            symbol,market=item
            if not isinstance(symbol,str) or not symbol.isascii() or len(symbol)!=4 or not symbol.isdigit() or symbol.startswith("0") or symbol in ("1589","1808"):
                raise ValueError("SYMBOL_SCOPE")
            if not isinstance(market,str) or market not in MARKETS or symbol in self.children:
                raise ValueError("MARKET_OR_DUPLICATE_SYMBOL")
            self.children[symbol]=c.Bridge(symbol,*MARKETS[market])
        self.auth=False
        self.ack=False
        self.by_id={}
        self.clock=None
        self.failed=False
        self.reason=None
        self.batch_requests=0

    def interrupt(self,reason="STREAM_INTERRUPTED"):
        self.failed=True
        self.reason=self.reason or reason
        for child in self.children.values():child.interrupt(self.reason)

    def scope(self,now):
        now=b.local(now)
        if not a.session(now):raise ValueError("SESSION_SCOPE")
        if self.clock is not None and (now<self.clock or now.date()!=self.clock.date()):
            raise ValueError("CLOCK_OR_SESSION_SCOPE")
        return now

    def advance(self,now):
        if self.failed:raise ValueError("ROUTER_INTERRUPTED")
        try:
            now=self.scope(now)
            for child in self.children.values():child.advance(now)
            self.clock=now
        except Exception:
            self.interrupt("CLOCK_OR_BAR_REVIEW")
            raise

    def receive(self,raw,now):
        if self.failed:raise ValueError("ROUTER_INTERRUPTED")
        try:
            now=self.scope(now)
            if not isinstance(raw,str) or len(raw.encode("utf-8"))>a.MAX_FRAME:
                raise ValueError("FRAME_SCOPE")
            z=json.loads(raw)
            if not isinstance(z,dict):raise ValueError("MESSAGE_SCOPE")
            event=z.get("event");data=z.get("data")
            request=None
            if event=="error":raise ValueError("PROVIDER_ERROR")
            elif event=="authenticated":
                if self.auth:raise ValueError("DUPLICATE_AUTH")
                for child in self.children.values():child.receive(raw,now)
                self.auth=True;self.batch_requests+=1
                symbols=list(self.children)
                request={"event":"subscribe","data":{"channel":"trades",
                    **({"symbol":symbols[0]} if len(symbols)==1 else {"symbols":symbols})}}
            elif event=="subscribed":
                if not self.auth or self.ack:raise ValueError("SUBSCRIPTION_STATE")
                if len(self.children)==1 and isinstance(data,dict):entries=[data]
                elif len(self.children)>1 and isinstance(data,list):entries=data
                else:raise ValueError("ACK_SHAPE")
                if len(entries)!=len(self.children):raise ValueError("ACK_COUNT")
                seen={};ids=set()
                for row in entries:
                    if not isinstance(row,dict):raise ValueError("ACK_SCOPE")
                    sid=row.get("symbol");cid=row.get("id")
                    if not isinstance(sid,str) or sid not in self.children or sid in seen or not isinstance(cid,str) or not cid or cid in ids or row.get("channel")!="trades":
                        raise ValueError("ACK_IDENTITY")
                    seen[sid]=row;ids.add(cid)
                if set(seen)!=set(self.children):raise ValueError("ACK_ROSTER")
                for sid,row in seen.items():
                    self.children[sid].receive(json.dumps({"event":"subscribed","data":row}),now)
                self.by_id={row["id"]:sid for sid,row in seen.items()}
                self.ack=True
            elif event in ("data","snapshot"):
                cid=z.get("id")
                if not self.ack or not isinstance(cid,str) or cid not in self.by_id:
                    raise ValueError("UNEXPECTED_CHANNEL_ID")
                sid=self.by_id[cid]
                if z.get("channel")!="trades" or not isinstance(data,dict) or data.get("symbol")!=sid:
                    raise ValueError("ROUTE_IDENTITY")
                self.children[sid].receive(raw,now)
                for other,child in self.children.items():
                    if other!=sid:child.advance(now)
            elif event in ("connected","heartbeat","pong"):
                for child in self.children.values():child.receive(raw,now)
            else:raise ValueError("UNKNOWN_EVENT")
            self.clock=now
            return request
        except Exception:
            self.interrupt("PROVIDER_OR_ROUTING_REVIEW")
            raise

    def snapshot(self,now):
        now=b.local(now)
        rows={}
        for sid,child in self.children.items():
            q=j.sample(child,child.clock or now)
            if self.failed or not self.ack:
                q={**q,"state":"DISCONNECTED" if self.failed else "CONNECTING"}
            rows[sid]=j.view(q,now)
        return {"status":"ROUTER_REVIEW_REQUIRED" if self.failed else "OFFLINE_MULTI_OBSERVATION",
            "reason":self.reason,"requested_symbols":len(self.children),
            "acknowledged_symbols":len(self.by_id),"batch_requests":self.batch_requests,
            "subscription_cap":MAX_SUBSCRIPTIONS,"logical_connection_cap":1,
            "symbols":rows,"all_prices_current_candidates":all(x["current_price_available"] for x in rows.values()),
            "live_connections":0,"automatic_reconnects":0,"account_plan_verified":False,
            "eligible_roster_verified":False,"full_market_coverage_verified":False,
            "full_session_continuity_verified":False,"live_provider_verified":False,
            "actual_predictions_issued":0,"orders_submitted":0,"production_neon_writes":0,
            "line_messages_sent":0,"trade_authorized":False,"model_release":"BLOCKED"}

if __name__=="__main__":
    print(json.dumps({"status":"V112K_OFFLINE_ROUTER_READY","subscription_cap":MAX_SUBSCRIPTIONS,
        "logical_connection_cap":1,"channel":"trades","markets":list(MARKETS),
        "live_connections":0,"automatic_reconnects":0,"actual_predictions_issued":0,
        "orders_submitted":0,"production_neon_writes":0,"line_messages_sent":0,
        "model_release":"BLOCKED"},indent=2))
