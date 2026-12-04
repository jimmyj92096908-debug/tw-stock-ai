from datetime import datetime,timedelta,timezone
import json
import unittest
from scripts import v112a_readonly_quote_probe as a

NOW=datetime(2026,12,7,2,0,tzinfo=timezone.utc)

def msg(event,data=None,**kwargs):
    return json.dumps({"event":event,"data":data,**kwargs})

def ready():
    p=a.Probe()
    assert p.receive(msg("authenticated",{}),NOW)=={"event":"subscribe","data":{"channel":"trades","symbol":"2330"}}
    p.receive(msg("subscribed",{"id":"one","channel":"trades","symbol":"2330"}),NOW)
    return p

def trade(serial=1,age=1,kind="data",**changes):
    return msg(kind,{"symbol":"2330","type":"EQUITY","exchange":"TWSE","market":"TSE",
        "time":int((NOW-timedelta(seconds=age)).timestamp()*1000000),"serial":serial,
        "price":100,"size":2,"volume":100,**changes},channel="trades",id="one")

class QuoteProbe(unittest.TestCase):
    def test_session_candidate(self):
        self.assertTrue(a.session(NOW))
        self.assertFalse(a.session(NOW-timedelta(days=2)))
        self.assertFalse(a.session(NOW+timedelta(hours=4)))
        self.assertFalse(a.session(NOW-timedelta(hours=2)))

    def test_fresh_trades_only(self):
        p=ready()
        p.receive(trade(kind="snapshot"),NOW)
        p.receive(trade(isTrial=True),NOW)
        for serial in range(1,4):p.receive(trade(serial=serial),NOW)
        r=p.report("PROBE_BUDGET_COMPLETE")
        self.assertEqual(r["status"],"V112A_FRESH_TRADES_OBSERVED")
        self.assertEqual(r["counts"]["fresh_trade"],3)
        self.assertEqual(r["counts"]["snapshot_not_live"],1)
        self.assertEqual(r["counts"]["nontrade_message"],1)
        self.assertEqual(r["observed_timestamp_age_seconds_max"],1)
        self.assertFalse(r["full_session_continuity_verified"])
        self.assertEqual(r["orders_submitted"],0)

    def test_reject_stale_duplicate_and_future(self):
        p=ready()
        p.receive(trade(age=20),NOW)
        p.receive(trade(age=-3),NOW)
        p.receive(trade(serial=1),NOW)
        p.receive(trade(serial=1),NOW)
        p.receive(trade(serial=2),NOW)
        p.receive(trade(serial=3),NOW)
        r=p.report("PROBE_BUDGET_COMPLETE")
        self.assertEqual(r["status"],"V112A_REVIEW_REQUIRED")
        self.assertEqual(r["counts"]["stale_or_clock_review"],2)
        self.assertEqual(r["counts"]["duplicate_or_out_of_order"],1)

    def test_subscription_state_and_provider_errors(self):
        p=a.Probe()
        with self.assertRaisesRegex(ValueError,"DATA_SUBSCRIPTION"):p.receive(trade(),NOW)
        p=ready()
        with self.assertRaisesRegex(ValueError,"DATA_SCOPE"):p.receive(trade(symbol="1589"),NOW)
        with self.assertRaisesRegex(ValueError,"PROVIDER_ERROR"):p.receive(msg("error",{"message":"private"},code=1001),NOW)
        self.assertEqual(p.report("PROVIDER_ERROR")["provider_error_code"],1001)
        self.assertNotIn("private",json.dumps(p.report("PROVIDER_ERROR")))

    def test_no_network_outside_session(self):
        class NoNetwork:
            def create_connection(self,*args,**kwargs):raise AssertionError("unexpected connection")
        r=a.live("synthetic",NoNetwork(),clock=lambda:NOW-timedelta(days=2))
        self.assertEqual(r["stop_reason"],"OUTSIDE_REGULAR_SESSION_CANDIDATE")
        self.assertFalse(r["authenticated"])

    def test_fake_transport_closes_no_retry(self):
        class Socket:
            def __init__(self):
                self.frames=iter([msg("authenticated",{}),msg("subscribed",{"id":"one","channel":"trades","symbol":"2330"}),trade(),msg("error",{},code=1001)])
                self.sent=[];self.closed=False
            def send(self,x):self.sent.append(json.loads(x))
            def recv(self):return next(self.frames)
            def close(self,**kwargs):self.closed=True
        class Transport:
            class WebSocketTimeoutException(Exception):pass
            def __init__(self):self.socket=Socket();self.calls=0
            def create_connection(self,*args,**kwargs):self.calls+=1;return self.socket
        w=Transport()
        r=a.live("synthetic-only",w,clock=lambda:NOW,monotonic=lambda:0)
        self.assertEqual(w.calls,1)
        self.assertTrue(w.socket.closed)
        self.assertEqual([m["event"] for m in w.socket.sent],["auth","subscribe"])
        self.assertEqual(r["stop_reason"],"PROVIDER_ERROR")
        self.assertNotIn("synthetic-only",json.dumps(r))

if __name__=="__main__":unittest.main()
