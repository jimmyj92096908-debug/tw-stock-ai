import unittest
from copy import deepcopy
from scripts import v113g_synthetic_cash_ledger as g

class Ledger(unittest.TestCase):
    def test_cost_rounding_and_tax(self):
        b=g.trade_cost(10000,1000,25,"BUY")
        self.assertEqual(b,{"fill_cents":10025,"gross_cents":10025000,
            "fee_cents":14286,"tax_cents":0,"cash_cents":10039286})
        s=g.trade_cost(10500,1000,25,"SELL")
        self.assertEqual(s,{"fill_cents":10473,"gross_cents":10473000,
            "fee_cents":14925,"tax_cents":31419,"cash_cents":10426656})

    def test_four_independent_books_three_costs(self):
        r=g.run()
        self.assertEqual(r["cost_scenario_books"],12)
        self.assertEqual(r["synthetic_closed_trades"],24)
        self.assertEqual(r["synthetic_cash_rejections"],12)
        self.assertEqual(r["synthetic_equity_rows"],288)
        self.assertEqual(r["books_sha256"],g.digest(r["books"]))
        for m in g.MARKETS:
            for h in g.HORIZONS:
                b=[z for z in r["books"] if (z["market"],z["horizon"])==(m,h)]
                self.assertEqual([x["bps"] for x in b],[10,25,50])
                self.assertGreater(b[0]["metrics"]["net_return"],b[1]["metrics"]["net_return"])
                self.assertGreater(b[1]["metrics"]["net_return"],b[2]["metrics"]["net_return"])
                self.assertEqual(b[1]["metrics"]["win_rate"],.5)
        self.assertFalse(r["profitability_verified"])
        self.assertEqual(r["model_release"],"BLOCKED")

    def test_equity_and_holding_boundaries(self):
        for h in g.HORIZONS:
            cal,p,q=g.fixture("twse")
            b=g.replay("twse",h,cal,p,q)
            self.assertEqual([r["exit"] for r in b["closed"]],[cal[h],cal[h]])
            self.assertTrue(all(r["entry"]==cal[1] for r in b["closed"]))
            for row in b["curve"]:
                self.assertEqual(row["equity_cents"],row["available_cash_cents"]+
                    row["unsettled_sale_cents"]+row["market_value_cents"])
                self.assertEqual(row["equity_cents"],g.INITIAL+
                    row["realized_pnl_cents"]+row["unrealized_pnl_cents"])
                self.assertGreaterEqual(row["available_cash_cents"],0)
            self.assertGreater(b["curve"][h]["unsettled_sale_cents"],0)
            self.assertEqual(b["curve"][h+1]["unsettled_sale_cents"],b["curve"][h]["unsettled_sale_cents"])
            self.assertEqual(b["curve"][h+2]["unsettled_sale_cents"],0)
            self.assertEqual(b["curve"][-1]["positions"],0)

    def test_sale_cash_not_spendable_before_settlement(self):
        cal,_,q=g.fixture("twse")
        p=[{"stock_id":"2001","signal_date":cal[0],"quantity":1},
           {"stock_id":"2003","signal_date":cal[5],"quantity":1},
           {"stock_id":"2003","signal_date":cal[6],"quantity":1}]
        b=g.replay("twse",5,cal,p,q,initial=11000)
        self.assertEqual([r["date"] for r in b["events"] if r["kind"]=="REJECT_CASH"],[cal[6]])
        self.assertEqual([r["date"] for r in b["events"] if r["kind"]=="SIM_BUY"],[cal[1],cal[7]])

    def test_overlap_explicit_rejection(self):
        cal,p,q=g.fixture("twse")
        p=[p[0],{**p[0],"signal_date":cal[1]}]
        b=g.replay("twse",5,cal,p,q)
        self.assertEqual([r["kind"] for r in b["events"]],["SIM_BUY","REJECT_OVERLAP","SIM_SELL"])

    def test_missing_mark_and_action_fail_closed(self):
        cal,p,q=g.fixture("twse")
        with self.assertRaisesRegex(ValueError,"ACTION_REVIEW"):
            g.replay("twse",5,cal,p,q,actions=[(cal[3],"2001")])
        q[cal[3]].pop("2001")
        with self.assertRaisesRegex(ValueError,"MISSING_OR_INVALID_QUOTE"):
            g.replay("twse",5,cal,p,q)

    def test_calendar_and_plan_validation(self):
        cal,p,q=g.fixture("twse")
        with self.assertRaisesRegex(ValueError,"PLAN_ORDER_OR_DUPLICATE"):
            g.replay("twse",5,cal,[p[0],p[0]],q)
        with self.assertRaisesRegex(ValueError,"ENDPOINT_NOT_OBSERVED"):
            g.replay("twse",20,cal[:20],p,q)
        with self.assertRaisesRegex(ValueError,"CALENDAR"):
            g.replay("twse",5,cal[::-1],p,q)
        with self.assertRaisesRegex(ValueError,"PLAN_ROW"):
            g.replay("twse",5,cal,[{**p[0],"stock_id":"1589"}],q)

    def test_metrics_and_undefined_ratios(self):
        c=[{"equity_cents":11000},{"equity_cents":8800},{"equity_cents":9900}]
        m=g.metrics(10000,c,[{"pnl_cents":2000},{"pnl_cents":-2100}])
        self.assertAlmostEqual(m["net_return"],-.01)
        self.assertAlmostEqual(m["max_drawdown"],.2)
        self.assertAlmostEqual(m["profit_factor"],2000/2100)
        self.assertEqual(m["win_rate"],.5)
        m=g.metrics(10000,[{"equity_cents":10000}]*2,[])
        self.assertIsNone(m["profit_factor"])
        self.assertIsNone(m["win_rate"])
        self.assertIsNone(m["sharpe_annualized_zero_rf"])

    def test_no_mutation(self):
        args=g.fixture("tpex");before=deepcopy(args)
        g.replay("tpex",20,*args)
        self.assertEqual(args,before)

if __name__=="__main__":unittest.main()
