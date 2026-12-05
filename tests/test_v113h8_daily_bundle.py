import unittest
from copy import deepcopy
from datetime import datetime,timezone
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch,Mock
from scripts import v113h8_daily_bundle as b
from tests.test_v113d6_post_cutoff_research_inference import fixture

DAY="2026-12-07"
NOW=lambda:datetime(2026,12,7,12,tzinfo=timezone.utc)

def book():
    rows=[{"hypothetical_quantity":1,"hypothetical_closed_pnl_cents":200},
          {"hypothetical_quantity":2,"hypothetical_closed_pnl_cents":-100},
          {"hypothetical_quantity":0,"hypothetical_closed_pnl_cents":0}]
    return {"market":"twse","signal_date":"2026-12-07","horizon":5,"primary_stride_arm":False,
        "path_count":3,"rows":rows,"rows_sha256":b.g.digest(rows),"initial_cents":10000,
        "settled":False,"net_return":None,"actual_fills":0,"entry_date_candidate":"2026-12-08",
        "endpoint_date_candidate":"2026-12-14","quote_liquidation_complete":True,
        "hypothetical_final_equity_cents":10100,"hypothetical_net_return":10100/10000-1,
        "quote_nav_curve":[{"date":"2026-12-08","quote_nav_cents":11000},
            {"date":"2026-12-09","quote_nav_cents":9000},
            {"date":"2026-12-14","quote_nav_cents":10200}]}

class Bundle(unittest.TestCase):
    def test_per_window_cost_metrics_exclude_zero_shares(self):
        q=book();before=deepcopy(q);r=b.window_summary(q)
        self.assertEqual(q,before)
        self.assertEqual(r["status"],"QUOTE_LIQUIDATION_COMPLETE")
        self.assertEqual(r["hypothetical_closed_positions"],2)
        self.assertEqual(r["hypothetical_win_rate"],.5)
        self.assertEqual(r["hypothetical_profit_factor"],2.)
        self.assertAlmostEqual(r["hypothetical_max_drawdown"],1-9000/11000)
        self.assertAlmostEqual(r["hypothetical_net_return"],.01)

    def test_unknown_and_no_aggregation(self):
        q=book();q.update(quote_liquidation_complete=False,hypothetical_final_equity_cents=None,
            hypothetical_net_return=None)
        q["quote_nav_curve"][-1]["quote_nav_cents"]=None
        r=b.summarize([q])
        self.assertEqual(r["status_counts"],{"ENDPOINT_REVIEW":1})
        self.assertIsNone(r["windows"][0]["hypothetical_net_return"])
        self.assertIsNone(r["windows"][0]["hypothetical_max_drawdown"])
        self.assertIsNone(r["portfolio_return"])
        self.assertIsNone(r["aggregate_sharpe"])
        with self.assertRaisesRegex(ValueError,"DUPLICATE_WINDOW"):b.summarize([q,q])

    def test_tamper_and_sell_cost_in_drawdown(self):
        q=book();q["quote_nav_curve"]=[{"date":"2026-12-14","quote_nav_cents":11000}]
        q["hypothetical_final_equity_cents"]=9900;q["hypothetical_net_return"]=-.01
        q["rows"][0]["hypothetical_closed_pnl_cents"]=0
        q["rows_sha256"]=b.g.digest(q["rows"])
        q["hypothetical_net_return"]=9900/10000-1
        self.assertAlmostEqual(b.window_summary(q)["hypothetical_max_drawdown"],.01)
        q["rows"][0]["hypothetical_quantity"]=9
        with self.assertRaisesRegex(ValueError,"BOOK_SCOPE"):b.window_summary(q)

    def test_six_day_summary(self):
        r=b.synthetic_summary(fixture()[1])
        self.assertEqual((r["research_windows"],r["selected_paths"]),(24,72))
        self.assertEqual(r["status_counts"],{"QUOTE_LIQUIDATION_COMPLETE":2,"HOLDING_PENDING":18,"ENTRY_PENDING":4})
        self.assertIsNone(r["portfolio_return"])

    def test_stage_order_and_failure_stop(self):
        order=[]
        def first(*args):order.append("state");return {}
        def second(*args):order.append("history");raise ValueError("stage failure")
        third=Mock()
        with patch.object(b.h,"advance_one",side_effect=first),patch.object(b.l,"run",side_effect=second),patch.object(b.s,"run",third):
            with self.assertRaisesRegex(ValueError,"stage failure"):
                b.stages(None,None,None,None,None,None,None,DAY,NOW)
        self.assertEqual(order,["state","history"])
        third.assert_not_called()

    def test_restart_and_failed_stage_no_bundle(self):
        with TemporaryDirectory() as t:
            root=Path(t);work=root/b.WORK
            args=(root,None,None,None,None,None,None,DAY,NOW)
            with patch.object(b.shutil,"disk_usage",return_value=Mock(free=2**40)):
                with patch.object(b,"stages",side_effect=ValueError("stage failure")):
                    with self.assertRaisesRegex(ValueError,"stage failure"):b.run(*args)
                self.assertFalse((work/(DAY+".json")).exists())
                self.assertFalse((root/(b.WORK+".lock")).exists())
                with patch.object(b,"stages",return_value={"stub":True}):
                    a=b.run(*args);self.assertEqual(b.run(*args),a)
                with patch.object(b,"stages",return_value={"stub":False}):
                    with self.assertRaisesRegex(ValueError,"SIGNAL_LEDGER_DRIFT"):b.run(*args)
                self.assertEqual(b.o.read(work/(DAY+".json")),a[0])

    def test_no_skip_and_early_gate(self):
        with TemporaryDirectory() as t:
            root=Path(t);work=root/b.WORK;work.mkdir()
            with self.assertRaisesRegex(ValueError,"BUNDLE_DATE_GAP"):b.check_previous(root,work,1)
            with patch.object(b,"stages") as stage:
                with self.assertRaisesRegex(ValueError,"CAPTURE_NOT_YET_ALLOWED"):
                    b.run(root,None,None,None,None,None,None,DAY,lambda:datetime(2026,12,5,12,tzinfo=timezone.utc))
                stage.assert_not_called()

if __name__=="__main__":unittest.main()
