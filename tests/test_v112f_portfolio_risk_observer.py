from datetime import date,datetime,timedelta
from decimal import Decimal as D
import unittest
from scripts import v112f_portfolio_risk_observer as f
from tests.test_v112d_breakout_risk_monitor import ready,tick
from tests.test_v112c_intraday_stream_bridge import START

def mark(symbol,price,age=1,stop_observed=False,stop=None):
    return f.Mark(symbol,price,START+timedelta(seconds=20-age),START+timedelta(seconds=20),
        stop_observed,stop)

NOW=START+timedelta(seconds=20)
LIMITS=f.Limits(".30",".70",".03")
POS=[f.Position("2330",100,9000,95),f.Position("2317",200,18000,85)]

class PortfolioRisk(unittest.TestCase):
    def test_valuation_and_weights(self):
        r=f.assess(POS,70000,[mark("2330",100),mark("2317",90)],LIMITS,NOW)
        self.assertEqual(D(r["equity"]),98000)
        self.assertEqual(D(r["invested_value"]),28000)
        self.assertEqual(D(r["unrealized_gross_pnl"]),1000)
        self.assertEqual(sum(D(p["stop_distance_exposure"]) for p in r["positions"]),1500)
        self.assertAlmostEqual(float(r["stop_distance_weight"]),1500/98000)
        self.assertEqual(r["limit_breaches"],[])
        self.assertFalse(r["trade_authorized"])
        self.assertFalse(r["position_verified"])

    def test_limits_and_stop_review(self):
        r=f.assess(POS,0,[mark("2330",90),mark("2317",100)],LIMITS,NOW)
        kinds={x["type"] for x in r["limit_breaches"]}
        self.assertEqual(kinds,{"STOP_REVIEW","SINGLE_WEIGHT","INVESTED_WEIGHT","STOP_DISTANCE_WEIGHT"})
        self.assertTrue(r["review_required"])
        self.assertFalse(r["stop_distance_is_maximum_loss"])

    def test_missing_and_stale_marks_not_zero(self):
        for marks,now in (([mark("2330",100)],NOW),
            ([mark("2330",100),mark("2317",90)],NOW+timedelta(seconds=11)),
            ([mark("2330",100),mark("2317",90)],NOW-timedelta(seconds=1))):
            r=f.assess(POS,70000,marks,LIMITS,now)
            self.assertEqual(r["status"],"INCOMPLETE_MARKS")
            self.assertIsNone(r["equity"])
            self.assertIsNone(r["limit_breaches"])
            self.assertTrue(r["review_required"])

    def test_latched_stop_even_after_recovery(self):
        x=ready(holding=True,stop=95)
        tick(x,1,1,90)
        now=tick(x,2,2,105)
        m=f.from_monitor(x,now)
        r=f.assess([POS[0]],70000,[m],LIMITS,now)
        self.assertTrue(r["review_required"])
        self.assertEqual(r["positions"][0]["status"],"STOP_REVIEW_REQUIRED")
        old=f.assess([POS[0]],70000,[m],LIMITS,now+timedelta(seconds=15))
        self.assertTrue(old["positions"][0]["stop_observation_declared"])
        with self.assertRaisesRegex(ValueError,"MONITOR_STOP_PARITY"):
            f.assess([f.Position("2330",100,9000,96)],70000,[m],LIMITS,now)
        x.interrupt()
        with self.assertRaisesRegex(ValueError,"MONITOR_MARK_UNAVAILABLE"):f.from_monitor(x,now)

    def test_invalid_scope(self):
        for args in (("1589",100,9000,95),("1808",100,9000,95),("2330",True,9000,95),
            ("2330",0,9000,95),("2330",100,"NaN",95),("2330",100,9000,0)):
            with self.assertRaises(ValueError):f.Position(*args)
        for args in ((".8",".7",".03"),(".1",".7","0"),(".1",".7","Infinity")):
            with self.assertRaises(ValueError):f.Limits(*args)
        with self.assertRaises(ValueError):mark("2330",100,age=11)
        with self.assertRaises(ValueError):f.assess(POS,-1,[],LIMITS,NOW)

    def test_duplicate_and_unexpected_symbols(self):
        for positions,marks in (([POS[0],POS[0]],[]),
            (POS,[mark("2330",100),mark("2330",100)]),
            (POS,[mark("1101",100)])):
            with self.assertRaisesRegex(ValueError,"DUPLICATE_OR_UNEXPECTED_SYMBOL"):
                f.assess(positions,70000,marks,LIMITS,NOW)

    def test_cash_only_and_no_automatic_trade(self):
        r=f.assess([],100000,[],LIMITS,NOW)
        self.assertEqual(D(r["equity"]),100000)
        self.assertEqual(D(r["invested_weight"]),0)
        self.assertEqual(r["orders_submitted"],0)
        self.assertFalse(r["fees_tax_slippage_included"])
        with self.assertRaisesRegex(ValueError,"NONPOSITIVE_EQUITY"):f.assess([],0,[],LIMITS,NOW)

if __name__=="__main__":unittest.main()
