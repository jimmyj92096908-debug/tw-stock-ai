from datetime import datetime,timedelta
import json
import unittest
from scripts import v112c_intraday_stream_bridge as c

START=datetime(2026,12,7,9,tzinfo=c.b.TZ)
def frame(event,data=None,**kwargs):
    return json.dumps({"event":event,"data":data,**kwargs})
def ready(at=START):
    x=c.Bridge()
    request=x.receive(frame("authenticated",{}),at)
    assert request=={"event":"subscribe","data":{"channel":"trades","symbol":"2330"}}
    x.receive(frame("subscribed",{"id":"test","channel":"trades","symbol":"2330"}),at)
    return x
def trade(seconds,serial=1,price=100,size=10,volume=10,event="data",**flags):
    t=START+timedelta(seconds=seconds)
    return frame(event,{"symbol":"2330","type":"EQUITY","exchange":"TWSE","market":"TSE",
        "time":int(t.timestamp()*1000000),"serial":serial,"price":price,"size":size,
        "volume":volume,**flags},channel="trades",id="test")
def feed(x,seconds,**kwargs):
    return x.receive(trade(seconds,**kwargs),START+timedelta(seconds=seconds+1))

class StreamBridge(unittest.TestCase):
    def test_six_minute_pipeline_and_no_forming_signals(self):
        x=ready()
        for i in range(6):
            feed(x,60*i+1,serial=i+1,price=100 if i<5 else 103,
                size=10 if i<5 else 30,volume=10*(i+1) if i<5 else 80)
        self.assertEqual(x.snapshot()["anomaly_candidates"],[])
        x.advance(START+timedelta(seconds=370))
        z=x.snapshot()
        self.assertEqual(z["observed_trades"],6)
        self.assertEqual(z["probe_fresh_trades"],6)
        self.assertEqual(len(z["anomaly_candidates"]),1)
        q=z["anomaly_candidates"][0]
        self.assertEqual(q["observed_volume_ratio_prior5"],"3")
        self.assertTrue(q["close_above_prior5_high"])
        self.assertFalse(q["trade_authorized"])
        self.assertFalse(z["full_market_coverage_verified"])

    def test_snapshot_trial_and_heartbeat_not_counted(self):
        x=ready()
        feed(x,1,event="snapshot")
        feed(x,2,isTrial=True)
        x.receive(frame("heartbeat",{}),START+timedelta(seconds=4))
        self.assertEqual(x.snapshot()["observed_trades"],0)
        self.assertEqual(x.snapshot()["bars"]["forming"],[])
        feed(x,5)
        self.assertEqual(x.snapshot()["observed_trades"],1)

    def test_missing_minute_prevents_comparison(self):
        x=ready()
        for serial,i in enumerate((0,1,2,4,5,6),1):
            feed(x,i*60+1,serial=serial,price=100+serial,size=serial*10,volume=serial*100)
        x.advance(START+timedelta(seconds=430))
        self.assertEqual(x.snapshot()["anomaly_candidates"],[])

    def test_partial_first_minute_prevents_comparison(self):
        x=ready(START+timedelta(seconds=20))
        for i in range(6):
            feed(x,i*60+25,serial=i+1,price=100+i,size=10,volume=10*(i+1))
        x.advance(START+timedelta(seconds=370))
        self.assertEqual(x.snapshot()["anomaly_candidates"],[])

    def test_duplicate_and_stale_fail_closed(self):
        for bad,now in ((trade(2),START+timedelta(seconds=3)),
                        (trade(2,serial=2),START+timedelta(seconds=20))):
            x=ready()
            feed(x,1)
            with self.assertRaisesRegex(ValueError,"TRADE_STREAM_REVIEW"):x.receive(bad,now)
            z=x.snapshot()
            self.assertEqual(z["status"],"STREAM_REVIEW_REQUIRED")
            self.assertTrue(z["bars"]["interrupted"])
            self.assertEqual(z["observed_trades"],1)
            with self.assertRaisesRegex(ValueError,"BRIDGE_INTERRUPTED"):feed(x,21,serial=3)

    def test_volume_regression_and_clock_failure(self):
        x=ready()
        feed(x,1,volume=100)
        with self.assertRaisesRegex(ValueError,"CUMULATIVE_VOLUME_REGRESSION"):feed(x,2,serial=2,volume=90)
        self.assertTrue(x.failed)
        self.assertEqual(x.snapshot()["observed_trades"],1)
        x=ready()
        feed(x,1)
        with self.assertRaisesRegex(ValueError,"CLOCK_REGRESSION"):x.advance(START)
        self.assertTrue(x.failed)

    def test_interruption_suppresses_candidates(self):
        x=ready()
        for i in range(6):feed(x,60*i+1,serial=i+1,price=100+i,volume=10*(i+1))
        x.advance(START+timedelta(seconds=370))
        self.assertEqual(len(x.snapshot()["anomaly_candidates"]),1)
        x.interrupt()
        self.assertEqual(x.snapshot()["anomaly_candidates"],[])

    def test_weekend_wrong_subscription_and_provider_error(self):
        x=c.Bridge()
        with self.assertRaisesRegex(ValueError,"SESSION_SCOPE"):
            x.receive(frame("authenticated",{}),START-timedelta(days=2))
        self.assertTrue(x.failed)
        x=c.Bridge()
        x.receive(frame("authenticated",{}),START)
        with self.assertRaisesRegex(ValueError,"SUBSCRIPTION_SCOPE"):
            x.receive(frame("subscribed",{"id":"test","channel":"trades","symbol":"2317"}),START)
        self.assertTrue(x.failed)
        x=ready()
        with self.assertRaisesRegex(ValueError,"PROVIDER_ERROR"):x.receive(frame("error",{},code=1001),START)
        self.assertTrue(x.failed)
        self.assertEqual(x.snapshot()["orders_submitted"],0)

if __name__=="__main__":unittest.main()
