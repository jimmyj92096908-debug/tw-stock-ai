import unittest
import numpy as np
from scripts.v75_frozen_ensemble_allocation import selections,weights,outcome,summarize,SLIPS
from scripts.v51_adaptive_ridge_research import net

class EnsembleAllocation(unittest.TestCase):
    def test_rank_fusion(self):
        p=np.column_stack([np.linspace(.1,.9,20),np.arange(20),np.arange(20)])
        r=selections(p)
        self.assertEqual(r["ensemble_top10"].tolist(),[19,18])
        self.assertEqual(r["ensemble_consensus"].tolist(),[19,18])
    def test_no_forced_consensus(self):
        p=np.column_stack([np.full(20,.4),np.ones(20),np.ones(20)])
        r=selections(p)
        self.assertEqual(len(r["ensemble_consensus"]),0)
        self.assertEqual(len(r["quadratic_nonnegative"]),20)
        self.assertEqual(len(r["cash"]),0)
    def test_tie_is_stable(self):
        p=np.column_stack([np.full(20,.5),np.zeros(20),np.zeros(20)])
        self.assertEqual(selections(p)["ensemble_top10"].tolist(),[0,1])
    def test_invalid_scores(self):
        with self.assertRaisesRegex(ValueError,"SCORE_INPUT"):
            selections(np.ones((20,3)))
    def test_small_selection_retains_cash(self):
        w=weights([.01,.02],.8,"equal_fixed")
        np.testing.assert_allclose(w,[.05,.05])
        self.assertAlmostEqual(w.sum(),.1)
    def test_breadth_budgets(self):
        for b,budget in ((.39,.25),(.4,.5),(.59,.5),(.6,.75)):
            self.assertAlmostEqual(weights(np.ones(100),b,"inverse_atr_breadth").sum(),budget)
    def test_inverse_atr_cap(self):
        w=weights([0.]+[.1]*19,.8,"inverse_atr_breadth")
        self.assertEqual(w[0],.05)
        self.assertTrue(np.all(w<=.05))
        self.assertLess(w.sum(),.75)
    def test_invalid_weights(self):
        for a,b in (([-1.],.5),([.1],1.2),([np.nan],.5)):
            with self.assertRaisesRegex(ValueError,"WEIGHT_INPUT"):
                weights(a,b,"equal_fixed")
    def test_missing_no_replacement(self):
        r=outcome([.1,np.nan],[.05,.05],10)
        self.assertIsNone(r["complete_net_return"])
        self.assertIsNone(r["upper_bound"])
        self.assertAlmostEqual(r["cash_fraction"],.9)
        self.assertAlmostEqual(r["total_loss_lower_scenario"],.05*net(.1,10)-.05)
    def test_cash_zero_all_costs(self):
        for s in SLIPS:
            r=outcome([],[],s)
            self.assertEqual(r["complete_net_return"],0)
            self.assertEqual(r["cash_fraction"],1)
    def test_cost_monotonicity(self):
        a=outcome([.1,-.1],[.05,.05],10)
        b=outcome([.1,-.1],[.05,.05],50)
        self.assertGreater(a["complete_net_return"],b["complete_net_return"])
    def test_compounding_incomplete(self):
        a=outcome([.1],[.05],10)
        b=outcome([np.nan],[.05],10)
        r=summarize([a,b])
        self.assertIsNone(r["all_window_compounded_net_if_complete"])
        self.assertEqual(r["complete_selected_windows"],1)
        self.assertAlmostEqual(r["all_window_compounded_lower_scenario"],
                               (1+a["complete_net_return"])*.95-1)
    def test_invalid_outcome(self):
        with self.assertRaisesRegex(ValueError,"OUTCOME_INPUT"):
            outcome([.1],[.06],10)

if __name__=="__main__":
    unittest.main()
