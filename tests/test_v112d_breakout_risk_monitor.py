from datetime import date,timedelta
from decimal import Decimal
import unittest
from scripts import v112d_breakout_risk_monitor as d
from tests.test_v112c_intraday_stream_bridge import START,frame,trade

DAY=date(2026,12,7)
PREV=date(2026,12,4)
def ready(holding=False,stop=95,at=START):
    x=d.Monitor(d.Plan("2330",PREV,DAY,Decimal(100),Decimal(stop),holding))
    x.receive(frame("authenticated",{}),at)
    x.receive(frame("subscribed",{"id":"test","channel":"trades","symbol":"2330"}),at)
    return x

def tick(x,sec,serial,price=100,**kwargs):
    now=START+timedelta(seconds=sec+1)
    x.receive(trade(sec,serial=serial,price=price,volume=serial*10,**kwargs),now)
    return now

def bars(x,prices,start=0):
    for i,p in enumerate(prices):
        now=tick(x,(start+i)*300+11,i+1,p)
    return now

class BreakoutRisk(unittest.TestCase):
    def test_two_closed_bars_and_false_breakout(self):
        x=ready()
        now=bars(x,[99,102,103])
        self.assertEqual(x.snapshot(now)["breakout_state"],"AWAITING_SECOND_CLOSE")
        self.assertEqual(len(x.events),1)
        now=tick(x,911,4,99)
        self.assertEqual(x.snapshot(now)["breakout_state"],"ABOVE_CONFIRMED_BREAKOUT")
        now=tick(x,1211,5,99)
        z=x.snapshot(now)
        self.assertEqual(z["breakout_state"],"BELOW_BREAKOUT")
        self.assertEqual([r["type"] for r in x.events],["BREAKOUT_FIRST_CLOSE_CANDIDATE",
            "BREAKOUT_CONFIRMED_CANDIDATE","BREAKOUT_FAILED_CANDIDATE"])
        self.assertFalse(z["trade_authorized"])

    def test_first_above_is_not_crossing(self):
        x=ready()
        now=bars(x,[102,103,104,105])
        self.assertEqual(x.snapshot(now)["breakout_state"],"ABOVE_WITHOUT_OBSERVED_CROSS")
        self.assertEqual(x.events,[])

    def test_rejection_before_confirmation(self):
        x=ready()
        now=bars(x,[99,102,99,98])
        self.assertEqual(x.snapshot(now)["breakout_state"],"BELOW_BREAKOUT")
        self.assertEqual(x.events[-1]["type"],"BREAKOUT_REJECTED_BEFORE_CONFIRMATION")

    def test_gap_cannot_confirm(self):
        x=ready()
        bars(x,[99,102])
        tick(x,911,3,103)
        now=tick(x,1211,4,104)
        self.assertEqual(x.snapshot(now)["breakout_state"],"ABOVE_WITHOUT_OBSERVED_CROSS")
        self.assertNotIn("BREAKOUT_CONFIRMED_CANDIDATE",[e["type"] for e in x.events])

    def test_stop_latched_and_frozen(self):
        x=ready(holding=True,stop=101)
        now=tick(x,1,1,100)
        z=x.snapshot(now)
        self.assertTrue(z["stop_alert_current"])
        self.assertEqual(z["stop_event_history"]["observed_price"],"100")
        now=tick(x,2,2,105)
        self.assertTrue(x.snapshot(now)["stop_alert_current"])
        self.assertFalse(x.snapshot(now)["intraday_stop_recalculated"])
        self.assertEqual(x.snapshot(now)["frozen_stop"],"101")
        y=ready(holding=False)
        now=tick(y,1,1,90)
        self.assertFalse(y.snapshot(now)["stop_level_observed_latched"])

    def test_stale_and_interruption_preserve_history_not_current_alert(self):
        x=ready(holding=True)
        now=tick(x,1,1,90)
        z=x.snapshot(now+timedelta(seconds=15))
        self.assertFalse(z["stop_alert_current"])
        self.assertTrue(z["stop_level_observed_latched"])
        self.assertEqual(z["breakout_state"],"UNAVAILABLE")
        x.interrupt()
        self.assertFalse(x.snapshot(now)["last_price_is_current_candidate"])

    def test_snapshot_trial_never_trigger_stop(self):
        x=ready(holding=True)
        tick(x,1,1,90,event="snapshot")
        now=tick(x,2,2,90,isTrial=True)
        self.assertFalse(x.snapshot(now)["stop_level_observed_latched"])
        self.assertEqual(x.snapshot(now)["status"],"OBSERVATION_UNAVAILABLE")

    def test_plan_scope_and_session(self):
        for args in (("1589",PREV,DAY,100,95,True),("2330",DAY,DAY,100,95,True),
            ("2330",PREV,DAY,100,101,False),("2330",PREV,DAY,100,95,1)):
            with self.assertRaises(ValueError):d.Plan(*args)
        x=ready()
        with self.assertRaisesRegex(ValueError,"PLAN_SESSION_SCOPE"):
            x.receive(frame("heartbeat",{}),START+timedelta(days=1))
        self.assertTrue(x.bridge.failed)

if __name__=="__main__":unittest.main()
