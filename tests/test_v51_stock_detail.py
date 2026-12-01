import tempfile
import unittest
from pathlib import Path
from scripts import v51_local_dashboard as ui
from scripts.v51_stock_detail import stock_details,candles
from tests import test_v51_daily_end_to_end as e2e

class StockDetail(unittest.TestCase):
    def test_authenticated_fixture_and_lookup(self):
        fixture=e2e.fixture()
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)
            _,marker,_,_,_=e2e.DailyEndToEnd().run_fixture(root,fixture,e2e.SIGNAL)
            data=ui.snapshot(root,marker,e2e.KEY,fixture[0]+[e2e.SIGNAL],fixture[-1],fixture[2],with_details=True)
            self.assertEqual(len(data["stock_details"]),20)
            r=data["stock_details"]["2000"]
            self.assertEqual(len(r["bars"]),60)
            self.assertEqual(len(r["features"]),15)
            self.assertEqual(r["raw_close"],12.)
            page=ui.render(data)
            self.assertIn(b'?stock=2000',page)
            result=ui.route_page("/abc?stock=2000","127.0.0.1:1","127.0.0.1:1","abc",page,data)
            html=result.decode()
            self.assertIn("2000",html)
            self.assertIn("研究用連續調整價格",html)
            self.assertIn("BLOCKED",html)
            self.assertEqual(html.count("<g>"),60)
            self.assertEqual(ui.route_page("/abc?","127.0.0.1:1","127.0.0.1:1","abc",page,data),page)
            for path,host in (("/bad?stock=2000","127.0.0.1:1"),("/abc?stock=9999","127.0.0.1:1"),
                              ("/abc?stock=2000&x=1","127.0.0.1:1"),("/abc?stock=2000","evil")):
                self.assertIsNone(ui.route_page(path,host,"127.0.0.1:1","abc",page,data))

    def test_invalid_feature_and_constant_candle(self):
        f=e2e.fixture()
        bars=[["2026-12-01",10.,10.,10.,10.,100]]*60
        self.assertEqual(candles(bars).count("<g>"),60)
        with self.assertRaises(ValueError):
            candles(bars[:59])
        from scripts.v51_mops_daily_score import score_rows
        joined=[[r["market"],r["stock_id"],r["technical"]+[0.,0.,0.]] for r in f[1]]
        scores=score_rows(f[-1]["models"],joined)
        with self.assertRaisesRegex(ValueError,"DETAIL_COHORT"):
            stock_details(f[1],[],scores,e2e.LAG)
