import unittest
import numpy as np
from scripts.v72_payoff_robustness import validate,parity,stress_mean,robustness
from scripts.v68_partial_position_research import position_stats
from scripts.v70_net_win_classification import empty_stats,summarize_group
from scripts.v51_adaptive_ridge_research import net

def row(y):
    return position_stats(y,list(range(len(y))),10)

class Robustness(unittest.TestCase):
    def test_cost_identity(self):
        gross=np.array([.15,-.05,.001])
        for slip in (0,10,25,50):
            self.assertAlmostEqual(stress_mean(float(net(gross,10).sum()),len(gross),slip),
                                   float(net(gross,slip).mean()),places=12)
    def test_cost_monotonicity(self):
        self.assertGreater(stress_mean(.1,3,10),stress_mean(.1,3,50))
    def test_empty(self):
        a=robustness([empty_stats()])
        self.assertEqual(a["selected"],0)
        self.assertIsNone(a["cost_sensitivity"][0]["known_mean_net"])
        self.assertIsNone(a["leave_one_active_window_out_min_mean"])
    def test_all_unknown(self):
        a=robustness([row([np.nan])])
        self.assertEqual(a["selected"],1)
        self.assertEqual(a["cost_sensitivity"][1]["all_selected_mean_total_loss_lower_bound"],-1)
        self.assertIsNone(a["cost_sensitivity"][1]["known_mean_net"])
    def test_missing_lower_bound(self):
        a=robustness([row([.1,np.nan])])
        self.assertAlmostEqual(a["cost_sensitivity"][1]["all_selected_mean_total_loss_lower_bound"],
                               (float(net(.1,10))-1)/2)
    def test_single_active_window(self):
        a=robustness([row([.1]),empty_stats()])
        self.assertEqual(a["leave_one_active_window_out_count"],0)
        self.assertEqual(a["largest_positive_window_share_of_positive_window_net_sums"],1)
    def test_concentration(self):
        a=robustness([row([.2]),row([-.05]),row([.01])])
        self.assertEqual(a["positive_known_mean_windows"],2)
        self.assertEqual(a["negative_known_mean_windows"],1)
        self.assertEqual(a["leave_one_active_window_out_count"],3)
        self.assertLess(a["leave_one_active_window_out_min_mean"],0)
    def test_unequal_window_size(self):
        a=robustness([row([.1]),row([-.01]*9)])
        self.assertNotAlmostEqual(a["equal_window_known_mean"],a["known_only_mean_net"])
    def test_bad_counts(self):
        a=row([.1])
        a["known"]=2
        with self.assertRaisesRegex(ValueError,"STATS_CONSERVATION"):
            validate(a)
    def test_bad_amounts(self):
        a=row([.1])
        a["net_sum"]=.5
        with self.assertRaisesRegex(ValueError,"STATS_AMOUNTS"):
            validate(a)
    def test_parent_parity(self):
        a=summarize_group([row([.1,np.nan])])
        parity(a,dict(a))
        with self.assertRaisesRegex(ValueError,"PARENT_SUMMARY"):
            parity(a,{**a,"wins":2})
    def test_invalid_slip(self):
        with self.assertRaisesRegex(ValueError,"STRESS_INPUT"):
            stress_mean(.1,1,11)

if __name__=="__main__":
    unittest.main()
