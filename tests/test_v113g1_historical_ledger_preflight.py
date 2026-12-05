import unittest
from copy import deepcopy
from scripts import v113g1_historical_ledger_preflight as x
from tests.test_v113e2_fixed_horizon_settlement_core import fixture

def candidate():
    w,days,s=fixture(extra=0)
    return w,s

def build(w,s,**kwargs):
    return x.window_candidate(w,x.c.evaluate_window(w,x.d.DATES,s),s,**kwargs)

class HistoricalLedger(unittest.TestCase):
    def test_fixed_precision(self):
        self.assertEqual(x.cents(1002500),10025)
        self.assertIsNone(x.cents(1002501))
        with self.assertRaisesRegex(ValueError,"QUOTE_UNITS"):x.cents(0)

    def test_integer_size_with_cost_and_maximality(self):
        for b in x.g.BPS:
            for budget in (0,10000,100000,1000000):
                qty,cost=x.size(10000,budget,b)
                self.assertLessEqual(cost,budget)
                self.assertGreater(x.g.trade_cost(10000,qty+1,b,"BUY")["cash_cents"],budget)

    def test_pending_holding_and_cash_conservation(self):
        w,s=candidate();before=deepcopy((w,s))
        r=build(w,s)
        self.assertEqual((w,s),before)
        self.assertEqual(r["counts"],{"SIZED_QUOTE_CANDIDATE":2})
        self.assertEqual(r["candidate_cash_cents"]+sum(z["hypothetical_cost_cents"] for z in r["rows"]),x.g.INITIAL)
        for i,day in enumerate(r["quote_nav_curve"]):
            self.assertEqual(day["quote_nav_cents"],r["candidate_cash_cents"]+
                sum(z["marks"][i]["market_value_cents"] for z in r["rows"]))
        self.assertFalse(r["settled"])
        self.assertIsNone(r["net_return"])
        self.assertEqual(r["actual_fills"],0)

    def test_later_gap_never_changes_entry_size(self):
        w,s=candidate();baseline=build(w,s)
        day=x.d.DATES[3]
        del s[day]["prices"]["twse","quote"]["twse","2330"]
        r=build(w,s)
        self.assertEqual([z["hypothetical_quantity"] for z in r["rows"]],
                         [z["hypothetical_quantity"] for z in baseline["rows"]])
        self.assertEqual(r["quote_nav_curve"][0],baseline["quote_nav_curve"][0])
        self.assertIsNotNone(r["quote_nav_curve"][1]["quote_nav_cents"])
        self.assertIsNone(r["quote_nav_curve"][2]["quote_nav_cents"])
        self.assertIsNone(r["quote_nav_curve"][3]["quote_nav_cents"])

    def test_later_action_and_entry_action(self):
        w,s=candidate();s[x.d.DATES[3]]["affected"].add(("twse","2330"))
        r=build(w,s)
        self.assertEqual(r["rows"][0]["entry_candidate_status"],"SIZED_QUOTE_CANDIDATE")
        self.assertIsNone(r["quote_nav_curve"][2]["quote_nav_cents"])
        w,s=candidate();s[x.d.DATES[1]]["affected"].add(("twse","2330"))
        r=build(w,s)
        self.assertEqual(r["rows"][0]["entry_candidate_status"],"ENTRY_ACTION_REVIEW")
        self.assertIsNone(r["candidate_cash_cents"])
        self.assertTrue(all(z["quote_nav_cents"] is None for z in r["quote_nav_curve"]))

    def test_pending_entry_not_fabricated(self):
        w,s=candidate();w.update(signal_date=x.d.DATES[-1],entry_date_candidate=None,primary_stride_arm=False)
        r=build(w,s)
        self.assertEqual(r["counts"],{"ENTRY_SESSION_NOT_OBSERVED":2})
        self.assertEqual(r["quote_nav_curve"],[])
        self.assertTrue(all(z["hypothetical_quantity"] is None for z in r["rows"]))

    def test_zero_share_is_explicit(self):
        w,s=candidate();r=build(w,s,initial=2)
        self.assertEqual(r["counts"],{"ZERO_SHARE_BUDGET":2})
        self.assertEqual(r["candidate_cash_cents"],2)
        self.assertTrue(all(z["quote_nav_cents"]==2 for z in r["quote_nav_curve"]))

    def test_core_tamper_fails(self):
        w,s=candidate();z=x.c.evaluate_window(w,x.d.DATES,s)
        z["rows"][0]["entry_open_units"]+=1
        with self.assertRaisesRegex(ValueError,"CORE_WINDOW_REPLAY"):
            x.window_candidate(w,z,s)

if __name__=="__main__":unittest.main()
