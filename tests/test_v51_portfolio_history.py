import unittest
from datetime import date,timedelta
from decimal import Decimal
from scripts.v51_portfolio import portfolio,render_portfolio
from scripts.v51_portfolio_history import history,render_history
import numpy as np

class PortfolioHistory(unittest.TestCase):
    def fixture(self):
        ds=[]
        d=date(2026,8,1)
        while len(ds)<60:
            if d.weekday()<5:
                ds.append(d.isoformat())
            d+=timedelta(days=1)
        x=np.tile([.01,-.01],30)[:59]
        def bars(returns):
            p=np.r_[100.,100*np.cumprod(1+returns)]
            return [[d,float(v),float(v),float(v),float(v),1] for d,v in zip(ds,p)]
        details={"2330":{"raw_close":100,"bars":bars(x)},"2317":{"raw_close":100,"bars":bars(-x)}}
        rows=[("2330",100,Decimal("10000")),("2317",100,Decimal("10000"))]
        return details,rows,ds[-1]

    def test_anticorrelation_cancels(self):
        d,rows,signal=self.fixture()
        r=history(portfolio(rows,d),d,signal)
        self.assertEqual(r["returns"],59)
        self.assertAlmostEqual(r["daily_sample_volatility"],0.,places=12)
        self.assertAlmostEqual(r["compound"],0.,places=12)
        self.assertAlmostEqual(r["highest_correlation_pairs"][0]["correlation"],-1.)
        self.assertFalse(r["actual_portfolio_performance"])

    def test_single_stock_tail(self):
        d,rows,signal=self.fixture()
        r=history(portfolio(rows[:1],d),d,signal)
        self.assertAlmostEqual(r["third_worst_day"],-.01)
        self.assertAlmostEqual(r["third_worst_day_value_change"],-100)
        self.assertEqual(r["correlation_pairs_available"],0)
        self.assertIn("並非已校準",render_history(r))

    def test_missing_and_unaligned(self):
        d,rows,signal=self.fixture()
        result=portfolio(rows,d)
        d["2317"]["bars"]=d["2317"]["bars"][1:]
        self.assertEqual(history(result,d,signal)["status"],"MISSING_60_SESSION_HISTORY")
        d,rows,signal=self.fixture()
        d["2317"]["bars"][0][0]="2026-07-31"
        self.assertEqual(history(portfolio(rows,d),d,signal)["status"],"UNALIGNED_HISTORY")
        del d["2317"]
        self.assertEqual(history(portfolio(rows,d),d,signal)["status"],"MISSING_CURRENT_PRICE")

    def test_invalid_and_constant(self):
        d,rows,signal=self.fixture()
        for b in d["2317"]["bars"]:
            b[4]=100.
        r=history(portfolio(rows,d),d,signal)
        self.assertEqual(r["correlation_pairs_available"],0)
        d["2317"]["bars"][10][4]=float("nan")
        self.assertEqual(history(portfolio(rows,d),d,signal)["status"],"INVALID_HISTORY_PRICE")

    def test_portfolio_page_integration(self):
        d,rows,signal=self.fixture()
        data={"research_only":True,"trade_authorized":False,"model_release":"BLOCKED",
              "prospective_holdout_started":False,"signal_date":signal,"stock_details":d}
        page=render_portfolio(data,"",result=portfolio(rows,d)).decode("utf-8")
        self.assertIn("近60交易日持股歷史風險情境",page)
        self.assertIn("59筆共同日報酬",page)
