import unittest
from scripts import v51_market_regime_diagnostic as r

class MarketRegimeDiagnostic(unittest.TestCase):
    def test_boundaries(self):
        self.assertEqual(r.regime(100,60),"strong_breadth")
        self.assertEqual(r.regime(100,40),"weak_breadth")
        self.assertEqual(r.regime(100,41),"mixed_breadth")
        self.assertEqual(r.regime(100,59),"mixed_breadth")
        for n,u in [(9,5),(10,11),(10,-1)]:
            with self.assertRaisesRegex(ValueError,"REGIME_COUNTS"):
                r.regime(n,u)

    def test_pre_rank_breadth(self):
        b=r.Breadth()
        for i in range(10):
            x=[0.]*15;x[1]=.1 if i<6 else -.1
            b.receive("twse" if i<5 else "tpex","2026-01-02",x)
        self.assertEqual(b.at("2026-01-02")["regime"],"strong_breadth")
        self.assertEqual(b.at("2026-01-02")["twse_rows"],5)
        x[1]=float("nan")
        with self.assertRaisesRegex(ValueError,"REGIME_FEATURE"):
            b.receive("twse","2026-01-02",x)

    def test_empty_group_not_zero_performance(self):
        result=r.summarize([])
        self.assertEqual(result["mixed_breadth"]["windows"],0)
        self.assertIsNone(result["mixed_breadth"]["models"]["linear"]["mean_window_auc"])

    def test_paired_summary(self):
        x={"auc":.6,"brier_improvement":.01}
        y={"auc":.5,"brier_improvement":-.01}
        out=r.summarize([{"regime":"strong_breadth","labeled":100,"linear":x,"interaction":y},
                         {"regime":"strong_breadth","labeled":200,"linear":y,"interaction":x}])
        g=out["strong_breadth"]
        self.assertEqual(g["labeled_rows"],300)
        self.assertAlmostEqual(g["models"]["linear"]["mean_window_auc"],.55)
        self.assertEqual(g["models"]["interaction"]["windows_beating_constant"],1)

    def test_bad_report(self):
        with self.assertRaisesRegex(ValueError,"REGIME_REPORT"):
            r.stratify({},[],r.Breadth(),{})
