import unittest
from copy import deepcopy
from scripts import v113h2_ledger_continuation as h
from tests.test_v113e2_fixed_horizon_settlement_core import fixture

def candidate(horizon=5,latest=False):
    w,days,s=fixture(h=horizon)
    s[h.DAY]=s.pop(days[-1])
    if latest:
        w.update(signal_date=h.d.DATES[-1],entry_date_candidate=None,primary_stride_arm=False)
    return w,s

def parent(w,s):
    prior={k:s[k] for k in h.d.DATES}
    return h.b.window_candidate(w,h.c.evaluate_window(w,h.d.DATES,prior),prior)

class Continuation(unittest.TestCase):
    def test_endpoint_cost_conservation_and_no_mutation(self):
        w,s=candidate();old=parent(w,s);before=deepcopy((w,s,old))
        r=h.append_window(w,old,s)
        self.assertEqual((w,s,old),before)
        self.assertEqual(r["endpoint_date_candidate"],h.DAY)
        self.assertTrue(r["quote_liquidation_complete"])
        self.assertFalse(r["settled"])
        self.assertIsNone(r["net_return"])
        self.assertEqual(r["actual_fills"],0)
        expected=sum(h.g.trade_cost(p,z["hypothetical_quantity"],25,"SELL")["cash_cents"]
            for p,z in zip((11000,9500),old["rows"]))
        self.assertEqual(r["hypothetical_final_equity_cents"],old["candidate_cash_cents"]+expected)
        self.assertEqual(r["hypothetical_unsettled_sale_proceeds_cents"],expected)
        self.assertEqual(r["hypothetical_final_equity_cents"],old["initial_cents"]+
            sum(z["hypothetical_closed_pnl_cents"] for z in r["rows"]))
        self.assertEqual(r["quote_nav_curve"][:-1],old["quote_nav_curve"])

    def test_twenty_day_pending_no_liquidation(self):
        w,s=candidate(20);old=parent(w,s)
        r=h.append_window(w,old,s)
        self.assertIsNone(r["endpoint_date_candidate"])
        self.assertIsNone(r["hypothetical_final_equity_cents"])
        self.assertEqual(r["quote_liquidation_counts"],{"PENDING_ENDPOINT":2})
        self.assertEqual(len(r["quote_nav_curve"]),5)

    def test_latest_entry_sizing_uses_new_day_only(self):
        w,s=candidate(latest=True);old=parent(w,s)
        s[h.DAY]["prices"]["twse","quote"]["twse","2330"]["open"]=105.
        r=h.append_window(w,old,s)
        self.assertEqual(r["entry_date_candidate"],h.DAY)
        self.assertEqual(r["rows"][0]["hypothetical_quantity"],h.b.size(10500,old["budget_per_path_cents"],25)[0])
        self.assertEqual(r["counts"],{"SIZED_QUOTE_CANDIDATE":2})
        self.assertEqual(len(r["quote_nav_curve"]),1)
        self.assertIsNone(r["hypothetical_net_return"])

    def test_prior_gap_is_sticky(self):
        w,s=candidate()
        del s[h.d.DATES[2]]["prices"]["twse","quote"]["twse","2330"]
        old=parent(w,s);r=h.append_window(w,old,s)
        self.assertIsNone(r["rows"][0]["marks"][-1]["market_value_cents"])
        self.assertIsNone(r["hypothetical_final_equity_cents"])
        self.assertEqual(r["quote_liquidation_counts"],{"ENDPOINT_REVIEW":1,"QUOTE_LIQUIDATION_CANDIDATE":1})
        self.assertEqual(r["rows"][0]["hypothetical_quantity"],old["rows"][0]["hypothetical_quantity"])

    def test_endpoint_action_blocks_whole_window(self):
        w,s=candidate();old=parent(w,s)
        s[h.DAY]["affected"].add(("twse","2330"))
        r=h.append_window(w,old,s)
        self.assertIsNone(r["quote_nav_curve"][-1]["quote_nav_cents"])
        self.assertIsNone(r["hypothetical_final_equity_cents"])
        self.assertIsNone(r["rows"][0]["hypothetical_exit_proceeds_cents"])
        self.assertIsNotNone(r["rows"][1]["hypothetical_exit_proceeds_cents"])

    def test_latest_entry_missing_quote(self):
        w,s=candidate(latest=True);old=parent(w,s)
        del s[h.DAY]["prices"]["twse","quote"]["twse","2330"]
        r=h.append_window(w,old,s)
        self.assertEqual(r["rows"][0]["entry_candidate_status"],"ENTRY_QUOTE_REVIEW")
        self.assertIsNone(r["candidate_cash_cents"])
        self.assertIsNone(r["quote_nav_curve"][-1]["quote_nav_cents"])

    def test_parent_tamper_rejected(self):
        w,s=candidate();old=parent(w,s)
        old["rows"][0]["hypothetical_quantity"]+=1
        with self.assertRaisesRegex(ValueError,"PARENT_WINDOW_DRIFT"):
            h.append_window(w,old,s)

if __name__=="__main__":unittest.main()
