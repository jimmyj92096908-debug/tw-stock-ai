from datetime import timedelta
import json
import threading
import unittest
from scripts import v112j_live_quote_console as j
from tests.test_v112i_live_readonly_bridge import FakeTransport,AUTH,SUB,tick,START,frame,trade

def observed():
    bridge=j.i.c.Bridge()
    bridge.receive(AUTH[1],START)
    bridge.receive(SUB[1],START)
    bridge.receive(tick(1,1)[1],START+timedelta(seconds=2))
    return bridge

class LiveConsole(unittest.TestCase):
    def test_initial_disconnected_and_no_prediction(self):
        q=j.view(j.initial(),START)
        self.assertFalse(q["current_price_available"])
        self.assertIsNone(q["current_observed_price"])
        self.assertIsNone(q["live_ai_prediction"])
        self.assertEqual(q["model_release"],"BLOCKED")

    def test_observed_timestamp_and_stale_suppression(self):
        now=START+timedelta(seconds=2)
        z=j.sample(observed(),now)
        q=j.view(z,now)
        self.assertEqual(q["current_observed_price"],"100")
        self.assertEqual(q["trade_time"],"2026-12-07T09:00:01+08:00")
        self.assertEqual(q["timestamp_age_seconds"],1)
        q=j.view(z,now+timedelta(seconds=11))
        self.assertIsNone(q["current_observed_price"])
        self.assertEqual(q["historical_price"],"100")
        self.assertIsNone(q["timestamp_age_seconds"])
        self.assertFalse(j.view(z,now-timedelta(seconds=1))["current_price_available"])

    def test_disconnect_removes_current_price_immediately(self):
        now=START+timedelta(seconds=2)
        x=j.Latest();x.observe(observed(),now)
        self.assertTrue(j.view(x.read()[0],now)["current_price_available"])
        x.disconnect("CONNECTION_CLOSED")
        q=j.view(x.read()[0],now)
        self.assertFalse(q["current_price_available"])
        self.assertEqual(q["historical_price"],"100")

    def test_snapshot_and_unaccepted_trade_not_current(self):
        x=j.i.c.Bridge()
        x.receive(AUTH[1],START);x.receive(SUB[1],START)
        now=START+timedelta(seconds=2)
        x.receive(trade(1,event="snapshot"),now)
        self.assertFalse(j.view(j.sample(x,now),now)["current_price_available"])
        y=observed()
        y.probe.counts["fresh_trade"]+=1
        self.assertFalse(j.view(j.sample(y,now),now)["current_price_available"])

    def test_worker_aggregates_bars_and_finishes_disconnected(self):
        w=FakeTransport([AUTH,SUB,tick(1,1),tick(20,2),tick(62,3),(71,None),(90,None)])
        latest=j.Latest()
        r=j.worker("synthetic-key",w,latest,threading.Event(),seconds=90,simulated=True,
            clock=w.clock,monotonic=w.monotonic)
        self.assertEqual(r["status"],"V112I_SYNTHETIC_PIPELINE_PASS")
        z,result=latest.read()
        self.assertEqual(r,result)
        self.assertEqual(z["state"],"DISCONNECTED")
        self.assertEqual(z["accepted_trades"],3)
        self.assertIn("1",z["latest_finalized_bars"])
        self.assertFalse(j.view(z,w.clock())["current_price_available"])
        self.assertTrue(w.closed)
        self.assertEqual(w.calls,1)
        self.assertNotIn("synthetic-key",json.dumps(z))
        self.assertFalse(r["live_bar_observation_pass"])

    def test_cancel_before_connect(self):
        w=FakeTransport([]);latest=j.Latest();cancel=threading.Event();cancel.set()
        r=j.worker("synthetic-key",w,latest,cancel,seconds=90,simulated=True,
            clock=w.clock,monotonic=w.monotonic)
        self.assertEqual(w.calls,0)
        self.assertEqual(r["stop_reason"],"USER_STOP")
        self.assertEqual(latest.read()[0]["state"],"DISCONNECTED")

    def test_provider_error_closes_and_preserves_history(self):
        w=FakeTransport([AUTH,SUB,tick(1,1),(3,frame("error",{"message":"private"},code=1000))])
        latest=j.Latest()
        r=j.worker("synthetic-key",w,latest,threading.Event(),seconds=90,simulated=True,
            clock=w.clock,monotonic=w.monotonic)
        z,_=latest.read()
        self.assertEqual(r["stop_reason"],"PROVIDER_ERROR")
        self.assertEqual(z["historical_price"],"100")
        self.assertFalse(j.view(z,w.clock())["current_price_available"])
        self.assertEqual(w.calls,1)
        self.assertNotIn("private",json.dumps(r))

if __name__=="__main__":unittest.main()
