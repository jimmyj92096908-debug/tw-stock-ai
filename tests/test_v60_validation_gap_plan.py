import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from scripts import v60_validation_gap_plan as g

class GapPlan(unittest.TestCase):
    def test_invalid_parent(self):
        with self.assertRaisesRegex(ValueError,"GAP_PLAN_PARENT"):
            g.collect({},[])

    def test_offline_missing_cache_and_group_conservation(self):
        groups={("twse","2025-01-03"):{"2330","2317"},("tpex","2025-01-03"):{"6488"}}
        refs={("twse","2330","2025-01-03"):{(5,"twse","2330","2025-01-02"),(20,"twse","2330","2025-01-02")},
              ("twse","2317","2025-01-03"):{(5,"twse","2317","2025-01-02")},
              ("tpex","6488","2025-01-03"):{(20,"tpex","6488","2025-01-02")}}
        with TemporaryDirectory() as tmp:
            r=g.inspect_groups(groups,refs,{("twse","2330","2025-01-03")},Path(tmp))
            self.assertEqual(r["unique_security_sessions"],3)
            self.assertEqual(r["market_date_groups"],2)
            self.assertEqual(r["cache_totals"]["no_complete_cache_pair"],3)
            self.assertEqual(r["entry_or_exit_unique_sessions"],1)
            self.assertEqual(r["jobs"][1]["affected_label_count"],3)
            self.assertEqual(r["jobs"][1]["entry_or_exit_stock_ids"],["2330"])

    def test_missing_reference_fails(self):
        with TemporaryDirectory() as tmp:
            with self.assertRaises(KeyError):
                g.inspect_groups({("twse","2025-01-03"):{"2330"}},{},set(),Path(tmp))
