"""V112C: offline provider-message to minute-bar bridge and observed anomaly candidates.

No socket connection here, no orders, no persistent ticks. The V112A
message contract remains unverified against a real stream. Neither an
observed bar nor a candidate is an executable trading signal.
"""
from datetime import datetime,timedelta,timezone
from decimal import Decimal
import json
from scripts import v112a_readonly_quote_probe as a
from scripts import v112b_intraday_bar_engine as b

REVIEW=("stale_or_clock_review","duplicate_or_out_of_order","timestamp_review","nontrade_or_schema_review")
LOOKBACK=5

class Bridge:
    def __init__(self,symbol=a.SYMBOL,exchange="TWSE",market="TSE"):
        self.probe=a.Probe(symbol,exchange,market)
        self.symbol=symbol
        self.bars=None
        self.failed=False
        self.reason=None
        self.volume=None
        self.observed_trades=0
        self.clock=None

    def interrupt(self,reason="STREAM_INTERRUPTED"):
        self.failed=True
        self.reason=self.reason or reason
        if self.bars is not None:self.bars.interrupt()

    def advance(self,now):
        if self.failed:raise ValueError("BRIDGE_INTERRUPTED")
        try:
            now=b.local(now)
            if self.clock is not None and now<self.clock:raise ValueError("CLOCK_REGRESSION")
            if self.bars is not None:self.bars.advance(now)
            self.clock=now
        except Exception:
            self.interrupt("CLOCK_OR_BAR_REVIEW")
            raise

    def receive(self,raw,now):
        if self.failed:raise ValueError("BRIDGE_INTERRUPTED")
        try:
            now=b.local(now)
            if self.clock is not None and now<self.clock:raise ValueError("CLOCK_REGRESSION")
            if not a.session(now):raise ValueError("SESSION_SCOPE")
            before=self.probe.counts.copy()
            old_subscription=self.probe.subscription
            request=self.probe.receive(raw,now)
            if any(self.probe.counts[k]>before[k] for k in REVIEW):
                raise ValueError("TRADE_STREAM_REVIEW")
            if old_subscription is None and self.probe.subscription is not None:
                # Subscription acknowledgement defines the beginning of
                # observation; no assumption that the earlier tape is known.
                self.bars=b.Bars(self.symbol,now.date(),now)
            if self.probe.counts["fresh_trade"]>before["fresh_trade"]:
                if self.bars is None:raise ValueError("MISSING_BAR_ENGINE")
                data=json.loads(raw)["data"]
                stamp=datetime(1970,1,1,tzinfo=timezone.utc)+timedelta(microseconds=data["time"])
                if self.volume is not None and data["volume"]<self.volume:
                    raise ValueError("CUMULATIVE_VOLUME_REGRESSION")
                trade=b.Trade(self.symbol,stamp,data["serial"],b.price(data["price"]),data["size"])
                self.bars.ingest(trade,now)
                self.volume=data["volume"]
                self.observed_trades+=1
            else:
                if self.bars is not None:self.bars.advance(now)
            self.clock=now
            return request
        except Exception:
            self.interrupt("PROVIDER_OR_BAR_REVIEW")
            raise

    def snapshot(self):
        s=self.bars.snapshot() if self.bars is not None else None
        return {"status":"STREAM_REVIEW_REQUIRED" if self.failed else "OFFLINE_OBSERVATION",
            "reason":self.reason,"observed_trades":self.observed_trades,
            "probe_fresh_trades":self.probe.counts["fresh_trade"],
            "authenticated":self.probe.auth,"subscription_acknowledged":self.probe.subscription is not None,
            "bars":s,"anomaly_candidates":anomalies(s) if s and not self.failed else [],
            "live_provider_verified":False,"full_market_coverage_verified":False,
            "session_continuity_verified":False,"orders_submitted":0,
            "production_neon_writes":0,"line_messages_sent":0,
            "model_release":"BLOCKED","trade_authorized":False}

def anomalies(snapshot):
    if snapshot["interrupted"]:return []
    rows=sorted((r for r in snapshot["finalized"] if r["period_minutes"]==1),key=lambda r:r["start"])
    result=[]
    for i in range(LOOKBACK,len(rows)):
        group=rows[i-LOOKBACK:i+1]
        if any(r["status"]!="TIME_FINALIZED_UNVERIFIED" or r["connected_after_bucket_start"]
            or r["short_session_tail"] or r["volume_observed_units"]<=0 for r in group):continue
        if any(x["end"]!=y["start"] for x,y in zip(group,group[1:])):continue
        prior,cur=group[:-1],group[-1]
        ratio=Decimal(cur["volume_observed_units"])*LOOKBACK/sum(r["volume_observed_units"] for r in prior)
        up=cur["close"]>max(r["high"] for r in prior)
        down=cur["close"]<min(r["low"] for r in prior)
        if ratio>=2 or up or down:
            result.append({"symbol":cur["symbol"],"bar_end":cur["end"].isoformat(),
                "observed_volume_ratio_prior5":str(ratio),"volume_spike_candidate":ratio>=2,
                "close_above_prior5_high":up,"close_below_prior5_low":down,
                "status":"OBSERVED_ANOMALY_CANDIDATE_UNVERIFIED",
                "full_bar_completeness_verified":False,"trade_authorized":False})
    return result

if __name__=="__main__":
    print(json.dumps({"status":"V112C_OFFLINE_BRIDGE_READY","lookback_minutes":LOOKBACK,
        "volume_ratio_threshold":2,"live_connections":0,"full_market_coverage_verified":False,
        "production_neon_writes":0,"line_messages_sent":0,"orders_submitted":0,
        "model_release":"BLOCKED"},indent=2))
