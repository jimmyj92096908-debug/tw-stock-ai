import unittest
from datetime import datetime,timezone
from scripts.v51_daily_increment_research import time_gate,verify_chip_report,quote_jobs,advance
from scripts.v51_next_session_technical import parse_actions
from scripts.v51_full_scope_technical import join_features

class DailyIncrement(unittest.TestCase):
    def test_local_after_close(self):
        self.assertFalse(time_gate(datetime(2026,12,1,7,29,tzinfo=timezone.utc)))
        self.assertTrue(time_gate(datetime(2026,12,1,7,30,tzinfo=timezone.utc)))
        self.assertFalse(time_gate(datetime(2026,12,2,8,tzinfo=timezone.utc)))
        with self.assertRaises(ValueError):
            time_gate(datetime(2026,12,1,16))
    def test_source_plan_and_report(self):
        self.assertEqual(len(quote_jobs()),7)
        self.assertEqual(len({(m,k) for m,k,_,_ in quote_jobs()}),7)
        with self.assertRaisesRegex(ValueError,"DAILY_CHIP_REPORT_DRIFT"):
            verify_chip_report({})
    def test_advance_identity(self):
        with self.assertRaisesRegex(ValueError,"DAILY_ADVANCE_IDENTITY"):
            advance({"market":"twse","stock_id":"2330"},{"market":"twse","stock_id":"2317"},["2026-11-30"])
    def test_new_signal_join(self):
        tech=[["twse","2330","2026-12-01",[1.]*12]]
        chip=[["twse","2330",[2.]*3]]
        self.assertEqual(join_features(tech,chip,signal="2026-12-01"),[("twse","2330",[1.]*12+[2.]*3)])
        with self.assertRaises(ValueError):
            join_features(tech,chip)
