import unittest
import numpy as np
from scripts.v51_financial_overlay_audit import Overlay,FUND,digest

class OverlayTest(unittest.TestCase):
    def fixture(self):
        row={"fundamental_provenance":{"financial_quarter":"2025Q3","revenue_month":"2025-10"}}
        r={"market":"twse","stock_id":"2330","signal_date":"2025-11-28",
           "financial_quarter":"2025Q3","factor":FUND[5],"numeric_value":12.,
           "target_row_sha256":digest(row),"research_only":True,"approved_for_training":False,
           "approved_for_live_use":False,"trade_authorized":False}
        x=np.ones(9);x[8]=np.nan
        return row,r,x
    def test_duplicate_agreement(self):
        row,r,x=self.fixture()
        a=Overlay()
        a.add({"rows":[r]},"a");a.add({"rows":[r]},"b")
        a.consume(("twse","2330","2025-11-28"),row,x)
        self.assertEqual(a.counts["distinct_research_overlay_cells"],1)
        self.assertEqual(a.counts["duplicate_agreeing_records"],1)
        self.assertTrue(np.isnan(x[8]))
    def test_conflict_and_numeric_preservation(self):
        row,r,x=self.fixture()
        a=Overlay()
        a.add({"rows":[r,{**r,"numeric_value":13.}]},"a")
        a.consume(("twse","2330","2025-11-28"),row,x)
        self.assertEqual(a.counts["conflicting_cells_quarantined"],1)
        self.assertFalse(a.accepted)
        b=Overlay();b.add({"rows":[r]},"a")
        x[8]=10
        b.consume(("twse","2330","2025-11-28"),row,x)
        self.assertFalse(b.accepted)
    def test_period_and_hash(self):
        row,r,x=self.fixture()
        a=Overlay()
        a.add({"rows":[{**r,"financial_quarter":"2025Q2"},{**r,"target_row_sha256":"0"*64}]},"a")
        a.consume(("twse","2330","2025-11-28"),row,x)
        self.assertFalse(a.accepted)
        self.assertEqual(a.sources["a"]["quarter_mismatch"],1)
        self.assertEqual(a.sources["a"]["target_hash_mismatch"],1)
