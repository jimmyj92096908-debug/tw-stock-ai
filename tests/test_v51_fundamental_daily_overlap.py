import unittest
import numpy as np
from scripts import v51_fundamental_daily_overlap as f

class FundamentalDailyOverlap(unittest.TestCase):
    def fixture(self):
        return f.Coverage(["2025-12-31","2026-01-02","2026-01-05"])

    def row(self,flags):
        return {"fundamental_provenance":dict(zip(f.FLAGS,flags))}

    def test_exact_match_not_forward_fill_or_market_switch(self):
        c=self.fixture()
        c.receive_sparse(("twse","2330","2025-12-31"),self.row([False]*3),np.ones(9))
        c.receive_daily("twse","2330","2025-12-31")
        c.receive_daily("twse","2330","2026-01-02")
        c.receive_daily("tpex","2330","2025-12-31")
        r=c.report()
        self.assertEqual(r["exact_overlap_rows"],1)
        self.assertEqual(r["daily_without_exact_financial_row"],2)
        self.assertEqual(r["by_year"]["2025"]["overlap_all_six_numeric"],1)
        self.assertEqual(r["by_year"]["2025"]["overlap_all_six_and_flags"],0)

    def test_numeric_and_flags_separate(self):
        c=self.fixture()
        x=np.ones(9)
        x[3]=np.nan
        c.receive_sparse(("twse","2330","2026-01-02"),self.row([True]*3),x)
        c.receive_daily("twse","2330","2026-01-02")
        r=c.report()["by_market"]["twse"]
        self.assertEqual(r["overlap_all_three_provenance_flags"],1)
        self.assertEqual(r["overlap_all_six_and_flags"],0)
        self.assertEqual(r["numeric_and_all_flags_by_factor"][f.FUND[0]],0)
        self.assertEqual(r["numeric_and_all_flags_by_factor"][f.FUND[1]],1)

    def test_duplicate_and_scope(self):
        c=self.fixture()
        k=("twse","2330","2026-01-02")
        c.receive_sparse(k,self.row([False]*3),np.ones(9))
        with self.assertRaisesRegex(ValueError,"FUSION_SPARSE_KEY"):
            c.receive_sparse(k,self.row([False]*3),np.ones(9))
        c.receive_daily(*k)
        with self.assertRaisesRegex(ValueError,"FUSION_DUPLICATE_MATCH"):
            c.receive_daily(*k)
        with self.assertRaisesRegex(ValueError,"FUSION_DAILY_KEY"):
            c.receive_daily("twse","1589","2026-01-02")

    def test_sparse_only_and_daily_only_year(self):
        c=self.fixture()
        c.receive_sparse(("twse","2330","2025-12-31"),self.row([False]*3),np.ones(9))
        c.receive_daily("tpex","6488","2026-01-02")
        r=c.report()
        self.assertIsNone(r["by_year"]["2025"]["exact_overlap_fraction_of_daily"])
        self.assertEqual(r["by_year"]["2026"]["exact_overlap_fraction_of_daily"],0.)
        self.assertEqual(r["sparse_without_exact_daily_row"],1)
