from datetime import timedelta
import json
import unittest
from scripts import v112i_live_readonly_bridge as i
from scripts import v112h_local_monitor_console as h
from tests.test_v112c_intraday_stream_bridge import START,frame,trade

class FakeTransport:
    class WebSocketTimeoutException(Exception):pass
    def __init__(self,events,origin=START):
        self.events=iter(events);self.origin=origin
        self.elapsed=0;self.calls=0;self.sent=[];self.closed=False
    def clock(self):return self.origin+timedelta(seconds=self.elapsed)
    def monotonic(self):return self.elapsed
    def create_connection(self,url,**kwargs):
        self.calls+=1
        if url!=i.a.URL or kwargs["redirect_limit"]!=0:raise AssertionError("connection scope")
        return self
    def send(self,raw):self.sent.append(json.loads(raw))
    def recv(self):
        try:sec,raw=next(self.events)
        except StopIteration:return ""
        self.elapsed=sec
        if raw is None:raise self.WebSocketTimeoutException()
        return raw
    def close(self,**kwargs):self.closed=True

AUTH=(0,frame("authenticated",{}))
SUB=(0,frame("subscribed",{"id":"test","channel":"trades","symbol":"2330"}))
def tick(sec,serial,**kw):return sec+1,trade(sec,serial=serial,volume=10*serial,**kw)
def run(events,**kwargs):
    w=FakeTransport(events,**kwargs)
    r=i.run("synthetic-key",w,clock=w.clock,monotonic=w.monotonic)
    return w,r

class LiveBridge(unittest.TestCase):
    def test_full_synthetic_transport_to_finalized_bar(self):
        w,r=run([AUTH,SUB,tick(1,1),tick(20,2),tick(62,3),
                 (71,None),(90,None)])
        self.assertEqual(r["status"],"V112I_SYNTHETIC_PIPELINE_PASS")
        self.assertEqual(r["accepted_trades"],3)
        self.assertEqual(r["finalized_observed_bars"]["1"],1)
        self.assertEqual(w.calls,1)
        self.assertTrue(w.closed)
        self.assertEqual([x["event"] for x in w.sent],["auth","subscribe"])
        self.assertFalse(r["live_bar_observation_pass"])
        self.assertFalse(r["last_price_current_after_disconnect"])
        self.assertNotIn("synthetic-key",json.dumps(r))

    def test_provider_error_never_retries(self):
        w,r=run([AUTH,(1,frame("error",{"message":"private"},code=1000))])
        self.assertEqual(r["stop_reason"],"PROVIDER_ERROR")
        self.assertEqual(r["provider_error_code"],1000)
        self.assertTrue(w.closed)
        self.assertEqual(w.calls,1)
        self.assertNotIn("private",json.dumps(r))

    def test_disconnect_and_duplicate_do_not_pass(self):
        for events,reason in (([AUTH,SUB,tick(1,1),(2,"")],"CONNECTION_CLOSED"),
            ([AUTH,SUB,tick(1,1),tick(2,1)],"TRANSPORT_OR_SCHEMA_REVIEW")):
            w,r=run(events)
            self.assertEqual(r["status"],"V112I_REVIEW_REQUIRED")
            self.assertEqual(r["stop_reason"],reason)
            self.assertEqual(w.calls,1)
            self.assertTrue(w.closed)

    def test_auth_and_silence_budgets(self):
        for events,reason in (([(16,None)],"AUTH_OR_SUBSCRIBE_TIMEOUT"),
            ([AUTH,SUB,(41,None)],"MESSAGE_TIMEOUT")):
            w,r=run(events)
            self.assertEqual(r["stop_reason"],reason)
            self.assertEqual(w.calls,1)
            self.assertTrue(w.closed)

    def test_weekend_and_budget_scope(self):
        w,r=run([],origin=START-timedelta(days=2))
        self.assertEqual(w.calls,0)
        self.assertEqual(r["stop_reason"],"OUTSIDE_SESSION_CANDIDATE")
        with self.assertRaisesRegex(ValueError,"PROBE_BUDGET"):i.run("test",w,seconds=91)

    def test_snapshot_not_a_trade(self):
        w,r=run([AUTH,SUB,(2,trade(1,event="snapshot")),(30,None),(60,None),(90,None)])
        self.assertEqual(r["accepted_trades"],0)
        self.assertEqual(r["status"],"V112I_REVIEW_REQUIRED")
        self.assertEqual(r["message_counts"]["snapshot_not_live"],1)

    def test_gui_stop_timestamp_is_taiwan(self):
        demo=h.Demo("holding")
        while not demo.done:demo.step()
        self.assertEqual(h.display(demo.view())["events"][0][0],"2026-12-07T09:00:02+08:00")

if __name__=="__main__":unittest.main()
