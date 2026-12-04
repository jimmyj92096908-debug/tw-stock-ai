from datetime import datetime,timedelta
import json
import unittest
from scripts import v112k_multi_symbol_stream_router as k

START=datetime(2026,12,7,9,tzinfo=k.b.TZ)
WATCH=(("2330","twse"),("6488","tpex"))
def at(n):return START+timedelta(seconds=n)
def frame(event,data=None,**fields):return json.dumps({"event":event,"data":data,**fields})
def ack(sid,cid,channel="trades"):return {"symbol":sid,"id":cid,"channel":channel}
ACKS=[ack("6488","b"),ack("2330","a")]
def tick(sid,cid,sec,serial=1,price=100,size=10,volume=10,event="data",**changes):
    exchange,market=k.MARKETS["twse" if sid=="2330" else "tpex"]
    data={"symbol":sid,"type":"EQUITY","exchange":exchange,"market":market,
        "time":int(at(sec).timestamp()*1000000),"serial":serial,
        "price":price,"size":size,"volume":volume,**changes}
    return frame(event,data,id=cid,channel="trades")
def ready():
    x=k.Router(WATCH)
    req=x.receive(frame("authenticated",{}),START)
    assert req=={"event":"subscribe","data":{"channel":"trades","symbols":["2330","6488"]}}
    x.receive(frame("subscribed",ACKS),START)
    return x
def feed(x,sid,cid,sec,**kwargs):x.receive(tick(sid,cid,sec,**kwargs),at(sec+1))

class MultiRouter(unittest.TestCase):
    def test_budget_and_identity(self):
        for watch in ([],[("100"+str(i),"twse") for i in range(6)],
            [("2330","twse"),("2330","tpex")],[("1589","twse")],[("1808","twse")],
            [("0050","twse")],[("2330","esb")]):
            with self.assertRaises(ValueError):k.Router(watch)
        x=k.Router([("100"+str(i),"twse") for i in range(5)])
        req=x.receive(frame("authenticated",{}),START)
        self.assertEqual(len(req["data"]["symbols"]),5)
        self.assertEqual(x.snapshot(START)["batch_requests"],1)
        with self.assertRaisesRegex(ValueError,"DUPLICATE_AUTH"):x.receive(frame("authenticated",{}),START)
        self.assertTrue(x.failed)

    def test_single_symbol_preserves_request_contract(self):
        x=k.Router([("2330","twse")])
        self.assertEqual(x.receive(frame("authenticated",{}),START)["data"],{"channel":"trades","symbol":"2330"})
        x.receive(frame("subscribed",ack("2330","a")),START)
        feed(x,"2330","a",1)
        self.assertTrue(x.snapshot(at(2))["all_prices_current_candidates"])

    def test_interleaved_bars_and_serials_are_independent(self):
        x=ready()
        feed(x,"2330","a",1,price=100,volume=10)
        feed(x,"6488","b",2,price=500,volume=10)
        feed(x,"2330","a",20,serial=2,price=105,volume=20)
        feed(x,"6488","b",21,serial=2,price=490,volume=20)
        x.advance(at(70))
        q=x.snapshot(at(70))
        one=q["symbols"]["2330"]["latest_finalized_bars"]["1"]
        two=q["symbols"]["6488"]["latest_finalized_bars"]["1"]
        self.assertEqual((one["open"],one["close"],one["observed_volume"]),("100","105",20))
        self.assertEqual((two["open"],two["close"],two["observed_volume"]),("500","490",20))
        self.assertEqual(q["symbols"]["2330"]["accepted_trades"],2)
        self.assertEqual(q["symbols"]["6488"]["accepted_trades"],2)
        self.assertFalse(q["all_prices_current_candidates"])
        self.assertEqual(q["acknowledged_symbols"],2)
        self.assertFalse(q["live_provider_verified"])

    def test_one_stale_symbol_does_not_become_current_from_other_symbol(self):
        x=ready()
        feed(x,"2330","a",1)
        feed(x,"6488","b",20,price=500)
        q=x.snapshot(at(21))
        self.assertIsNone(q["symbols"]["2330"]["current_observed_price"])
        self.assertEqual(q["symbols"]["2330"]["historical_price"],"100")
        self.assertEqual(q["symbols"]["6488"]["current_observed_price"],"500")
        self.assertFalse(q["all_prices_current_candidates"])
        x.interrupt()
        q=x.snapshot(at(21))
        self.assertTrue(all(not r["current_price_available"] for r in q["symbols"].values()))

    def test_ack_missing_duplicate_and_unexpected_identity(self):
        for rows in ([ACKS[0]],[ack("6488","a"),ack("2330","a")],
            [ack("6488","b"),ack("6488","a")],[ACKS[0],ack("2317","a")],
            [ACKS[0],ack("2330","a","books")]):
            x=k.Router(WATCH);x.receive(frame("authenticated",{}),START)
            with self.assertRaises(ValueError):x.receive(frame("subscribed",rows),START)
            self.assertTrue(x.failed)
            self.assertEqual(x.snapshot(START)["acknowledged_symbols"],0)

    def test_cross_symbol_unknown_channel_and_wrong_market_fail_closed(self):
        for raw in (tick("2330","b",2),tick("2330","unknown",2),
            tick("6488","b",2,exchange="TWSE",market="TSE")):
            x=ready();feed(x,"2330","a",1)
            with self.assertRaises(ValueError):x.receive(raw,at(3))
            q=x.snapshot(at(3))
            self.assertEqual(q["status"],"ROUTER_REVIEW_REQUIRED")
            self.assertEqual(q["symbols"]["2330"]["historical_price"],"100")
            self.assertTrue(all(not r["current_price_available"] for r in q["symbols"].values()))

    def test_snapshots_trial_and_provider_error(self):
        x=ready()
        feed(x,"2330","a",1,event="snapshot")
        feed(x,"6488","b",2,isTrial=True)
        self.assertTrue(all(r["accepted_trades"]==0 for r in x.snapshot(at(3))["symbols"].values()))
        feed(x,"6488","b",3)
        with self.assertRaisesRegex(ValueError,"PROVIDER_ERROR"):x.receive(frame("error",{"message":"private"}),at(5))
        q=x.snapshot(at(5))
        self.assertEqual(q["live_connections"],0)
        self.assertEqual(q["orders_submitted"],0)
        self.assertEqual(q["model_release"],"BLOCKED")
        self.assertNotIn("private",json.dumps(q))

    def test_clock_regression_and_weekend_fail_closed(self):
        x=ready();feed(x,"2330","a",1)
        with self.assertRaisesRegex(ValueError,"CLOCK_OR_SESSION_SCOPE"):x.advance(START)
        self.assertTrue(x.failed)
        x=k.Router(WATCH)
        with self.assertRaisesRegex(ValueError,"SESSION_SCOPE"):
            x.receive(frame("authenticated",{}),START-timedelta(days=2))
        self.assertTrue(x.failed)

if __name__=="__main__":unittest.main()
