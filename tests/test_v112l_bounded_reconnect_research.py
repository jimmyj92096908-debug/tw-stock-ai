from datetime import timedelta
import json
import unittest
from scripts import v112l_bounded_reconnect_research as l
from tests.test_v112k_multi_symbol_stream_router import START,WATCH,ACKS,at,frame,tick

def connect(x,seconds):
    g=x.open_attempt(at(seconds))
    req=x.receive(g,frame("authenticated",{}),at(seconds))
    assert req["data"]["symbols"]==["2330","6488"]
    x.receive(g,frame("subscribed",ACKS),at(seconds))
    return g

def trade(x,g,sid,cid,seconds,**kwargs):
    x.receive(g,tick(sid,cid,seconds,**kwargs),at(seconds+1))

class RecoveryLifecycle(unittest.TestCase):
    def test_gap_and_generation_isolation(self):
        x=l.Recovery(WATCH,START)
        g=connect(x,0)
        trade(x,g,"2330","a",1,price=100)
        trade(x,g,"6488","b",2,price=500)
        self.assertTrue(x.snapshot(at(3))["current_prices_available"])
        x.disconnect(g,"CONNECTION_CLOSED",at(4),socket_closed_declared=True)
        q=x.snapshot(at(4))
        self.assertEqual(q["state"],"BACKOFF")
        self.assertFalse(q["current_prices_available"])
        self.assertIsNone(q["active_segment"])
        self.assertEqual(q["retired_segments"][0]["symbols"]["2330"]["historical_price"],"100")
        with self.assertRaisesRegex(ValueError,"BACKOFF_NOT_ELAPSED"):x.open_attempt(at(8))
        g2=connect(x,9)
        self.assertEqual(g2,2)
        self.assertFalse(x.snapshot(at(9))["current_prices_available"])
        with self.assertRaisesRegex(ValueError,"GENERATION_SCOPE"):
            x.receive(g,tick("2330","a",99),at(100))
        trade(x,g2,"2330","a",10,price=110)
        self.assertIsNone(x.snapshot(at(11))["active_segment"]["symbols"]["6488"]["current_observed_price"])
        x.advance(g2,at(70))
        q=x.snapshot(at(70))
        row=q["active_segment"]["symbols"]["2330"]["latest_finalized_bars"]["1"]
        self.assertEqual(row["open"],"110")
        self.assertEqual(row["observed_volume"],10)
        self.assertTrue(row["partial_start"])
        self.assertFalse(q["segments_merged"])
        self.assertFalse(q["full_session_continuity_verified"])

    def test_backoff_and_retry_budget(self):
        x=l.Recovery(WATCH,START)
        g=connect(x,0)
        for end,begin in ((3,8),(11,26),(29,59)):
            x.disconnect(g,"MESSAGE_TIMEOUT",at(end),socket_closed_declared=True)
            self.assertEqual(x.snapshot(at(end))["state"],"BACKOFF")
            g=connect(x,begin)
        x.disconnect(g,"CONNECTION_CLOSED",at(62),socket_closed_declared=True)
        q=x.snapshot(at(62))
        self.assertEqual(q["reason"],"RETRY_BUDGET_EXHAUSTED")
        self.assertEqual(q["logical_attempts"],4)
        self.assertEqual(q["logical_reconnects"],3)
        self.assertEqual(len(q["retired_segments"]),4)
        with self.assertRaisesRegex(ValueError,"TERMINAL"):x.open_attempt(at(100))

    def test_close_not_confirmed_never_reconnects(self):
        x=l.Recovery(WATCH,START);g=connect(x,0)
        x.disconnect(g,"CONNECTION_CLOSED",at(1),socket_closed_declared=False)
        q=x.snapshot(at(1))
        self.assertTrue(q["socket_close_confirmation_required"])
        self.assertEqual(q["reason"],"CLOSE_NOT_CONFIRMED")
        self.assertFalse(q["current_prices_available"])
        with self.assertRaises(ValueError):x.open_attempt(at(20))

    def test_pre_auth_and_provider_errors_not_retried(self):
        x=l.Recovery(WATCH,START);g=x.open_attempt(START)
        x.disconnect(g,"MESSAGE_TIMEOUT",at(2),socket_closed_declared=True)
        self.assertEqual(x.snapshot(at(2))["state"],"TERMINAL")
        for reason in ("PROVIDER_ERROR","AUTH_OR_SUBSCRIBE_TIMEOUT","TRANSPORT_OR_SCHEMA_REVIEW","private secret"):
            x=l.Recovery(WATCH,START);g=connect(x,0)
            x.disconnect(g,reason,at(1),socket_closed_declared=True)
            q=x.snapshot(at(1))
            self.assertEqual(q["state"],"TERMINAL")
            self.assertNotIn("private secret",json.dumps(q))

    def test_malformed_frame_terminates_and_requires_close(self):
        x=l.Recovery(WATCH,START);g=connect(x,0)
        trade(x,g,"2330","a",1)
        with self.assertRaises(ValueError):x.receive(g,tick("6488","a",2),at(3))
        q=x.snapshot(at(3))
        self.assertEqual(q["state"],"TERMINAL")
        self.assertEqual(q["reason"],"PROVIDER_OR_ROUTING_REVIEW")
        self.assertTrue(q["socket_close_confirmation_required"])
        self.assertIsNone(q["active_segment"])

    def test_clock_regression_and_user_stop(self):
        x=l.Recovery(WATCH,START);g=connect(x,0)
        trade(x,g,"2330","a",1)
        with self.assertRaisesRegex(ValueError,"CLOCK_REGRESSION"):x.advance(g,START)
        self.assertEqual(x.snapshot(at(2))["reason"],"CLOCK_REVIEW")
        x=l.Recovery(WATCH,START);g=connect(x,0)
        x.stop(at(1))
        q=x.snapshot(at(1))
        self.assertEqual(q["reason"],"USER_STOP")
        self.assertTrue(q["socket_close_confirmation_required"])
        self.assertFalse(q["current_prices_available"])

    def test_budget_weekend_and_session_boundary(self):
        x=l.Recovery(WATCH,START-timedelta(days=2))
        with self.assertRaisesRegex(ValueError,"TERMINAL"):x.open_attempt(START-timedelta(days=2))
        x=l.Recovery(WATCH,START);g=connect(x,0)
        self.assertFalse(x.snapshot(at(480))["current_prices_available"])
        with self.assertRaisesRegex(ValueError,"SESSION_OR_BUDGET_END"):x.advance(g,at(480))
        self.assertEqual(x.snapshot(at(480))["state"],"TERMINAL")
        x=l.Recovery(WATCH,at(16197));g=connect(x,16197)
        x.disconnect(g,"CONNECTION_CLOSED",at(16199),socket_closed_declared=True)
        self.assertEqual(x.snapshot(at(16199))["reason"],"SESSION_OR_BUDGET_END")

    def test_read_only_and_snapshot_history_copy(self):
        x=l.Recovery(WATCH,START);g=connect(x,0)
        x.disconnect(g,"CONNECTION_CLOSED",at(1),socket_closed_declared=True)
        q=x.snapshot(at(1))
        q["retired_segments"][0]["symbols"].clear()
        q=x.snapshot(at(1))
        self.assertEqual(len(q["retired_segments"][0]["symbols"]),2)
        for key in ("live_connections","actual_predictions_issued","orders_submitted","production_neon_writes","line_messages_sent"):
            self.assertEqual(q[key],0)
        self.assertEqual(q["model_release"],"BLOCKED")
        self.assertFalse(q["trade_authorized"])
        self.assertFalse(q["missing_ticks_imputed"])
        json.dumps(q,allow_nan=False)

if __name__=="__main__":unittest.main()
