import unittest
from scripts.v51_mops_risk_audit import sequence_metrics,summarize,equivalent
class RiskAudit(unittest.TestCase):
    def test_compound_drawdown(self):
        x=sequence_metrics([.1,-.2,.1])
        self.assertAlmostEqual(x["compound"],-.032)
        self.assertAlmostEqual(x["max_drawdown"],-.2)
        self.assertAlmostEqual(x["win_rate"],2/3)
    def test_small_sample(self):
        self.assertIsNone(sequence_metrics([])["compound"])
        self.assertIsNone(sequence_metrics([.1])["unannualized_mean_over_std"])
        self.assertIsNone(sequence_metrics([0.,0.])["unannualized_mean_over_std"])
    def test_invalid_values(self):
        for a in ([-1],[float("nan")],[float("inf")]):
            with self.assertRaises(ValueError):
                sequence_metrics(a)
    def test_missing_and_cost(self):
        rows=[{"signal_date":"2025-01-02","exit_date":"2025-01-09","missing_labels":0,"overlay_gross":.02,"benchmark_overlay_gross":.01},
              {"signal_date":"2025-01-10","exit_date":"2025-01-17","missing_labels":1,"overlay_gross":None,"benchmark_overlay_gross":None}]
        x=summarize(rows,5)
        self.assertEqual(x["missing_windows"],1)
        self.assertFalse(x["full_scheduled_window_coverage"])
        s=x["slippage_bps_per_side"]
        self.assertGreater(s["0"]["strategy_complete_window_sequence"]["mean"],s["50"]["strategy_complete_window_sequence"]["mean"])
        with self.assertRaises(ValueError):
            summarize(rows+rows,5)
    def test_strict_prior_compare(self):
        self.assertTrue(equivalent({"a":[.1]},{"a":[.1+1e-12]}))
        self.assertFalse(equivalent({"a":[.1]},{"a":[.2]}))
        self.assertFalse(equivalent(True,1))
