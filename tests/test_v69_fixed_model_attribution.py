import unittest
import numpy as np
from scripts.v69_fixed_model_attribution import selections,check_stats,evaluate_window,summarize,MODELS,GROUPS
from scripts.v68_partial_position_research import position_stats

class Attribution(unittest.TestCase):
    def test_top_bottom(self):
        a,b=selections(np.arange(10))
        self.assertEqual(a.tolist(),[9,8])
        self.assertEqual(b.tolist(),[1,0])
    def test_ties_disjoint(self):
        a,b=selections(np.ones(11))
        self.assertEqual(len(a),3)
        self.assertFalse(set(a)&set(b))
    def test_invalid_rank(self):
        for p in ([1,2],[float("nan")]*10,np.ones((10,1))):
            with self.assertRaisesRegex(ValueError,"RANK_INPUT"):
                selections(p)
    def test_parity(self):
        a=position_stats([.1,-.1],[0,1],10)
        check_stats(a,dict(a))
    def test_count_drift(self):
        a=position_stats([.1,-.1],[0,1],10)
        with self.assertRaisesRegex(ValueError,"V68_COUNT"):
            check_stats(a,{**a,"wins":2})
    def test_value_drift(self):
        a=position_stats([.1,-.1],[0,1],10)
        with self.assertRaisesRegex(ValueError,"V68_VALUE"):
            check_stats(a,{**a,"net_sum":1.})
    def test_keys_drift(self):
        with self.assertRaisesRegex(ValueError,"V68_KEYS"):
            check_stats({"wins":1},{})
    def test_null_drift(self):
        with self.assertRaisesRegex(ValueError,"V68_NULL"):
            check_stats({"value":None},{"value":0})
    def window(self):
        a=np.zeros((10,17))
        a[:,0]=np.arange(10)
        a[:,15]=np.linspace(-.1,.1,10)
        a[9,15]=np.nan
        models={k:(np.zeros(len(c)),np.ones(len(c)),np.array([1.]+[0.]*(len(c)-1)),0.,1000,60)
                for k,c in MODELS.items()}
        return evaluate_window(a,models,5)
    def test_missing_rank_not_replaced(self):
        r=self.window()
        self.assertEqual(set(r["groups"]),set(GROUPS))
        self.assertEqual(r["groups"]["technical12_top"]["10"]["selected"],2)
        self.assertEqual(r["groups"]["technical12_top"]["10"]["known"],1)
        self.assertEqual(r["groups"]["technical12_bottom"]["10"]["known"],2)
        self.assertEqual(r["groups"]["all_cohort"]["10"]["known"],9)
    def test_summary(self):
        r=summarize([self.window()])
        self.assertEqual(r["scheduled_windows"],1)
        self.assertGreater(r["equal_window_diagnostic_excess_at_10bps"]["technical12_top"]["mean_known_only_window_excess"],0)
        self.assertLess(r["equal_window_diagnostic_excess_at_10bps"]["technical12_bottom"]["mean_known_only_window_excess"],0)
    def test_no_windows(self):
        with self.assertRaisesRegex(ValueError,"EMPTY_PERIOD"):
            summarize([])

if __name__=="__main__":
    unittest.main()
