import unittest
from unittest.mock import patch
import numpy as np
from scripts import v94_matched_factor_research as v

def matrix(n=20):
    x=np.linspace(-.9,.9,n)
    a=np.column_stack([x*(j+1)/24 for j in range(24)]+[x/20,x/10])
    return a

CAL=[str(i) for i in range(200)]

class MatchedResearch(unittest.TestCase):
    def test_purge_boundary(self):
        train,schedule=v.split({i:matrix() for i in (10,14,15,20,26,31)},20,40,5)
        self.assertEqual([i for i,a in train],[10,14])
        self.assertEqual(schedule,[20,26])
    def test_schedule_ignores_missing_outcomes(self):
        a=matrix()
        a[:,24:]=np.nan
        train,schedule=v.split({20:a,26:matrix()},20,40,5)
        self.assertEqual(schedule,[20,26])
        self.assertEqual(train,[])
    def test_missing_train_label_not_zero(self):
        a=matrix()
        a[0,24]=np.nan
        train,_=v.split({10:a},20,40,5)
        self.assertEqual(len(train[0][1]),19)
    def test_insufficient_blocks_no_fit(self):
        with patch.object(v,"fit",side_effect=AssertionError("unexpected fit")):
            r=v.compare({10:matrix(),20:matrix()},CAL,20,40,5)
        self.assertEqual(r["model_fit_runs"],0)
        self.assertIn("INSUFFICIENT_TRAINING",r["blockers"])
    def test_missing_eval_labels_no_fit(self):
        days={i:matrix() for i in range(60)}
        a=matrix()
        a[:,24]=np.nan
        days.update({i:a.copy() for i in (80,86,92,98,104)})
        r=v.compare(days,CAL,80,120,5)
        self.assertEqual(r["scheduled_windows"],5)
        self.assertEqual(r["label_eligible_windows"],0)
        self.assertEqual(r["model_fit_runs"],0)
    def test_fit_and_matched_comparison(self):
        days={i:matrix() for i in list(range(60))+[80,86,92,98,104]}
        r=v.compare(days,CAL,80,120,5)
        self.assertEqual(r["model_fit_runs"],2)
        self.assertEqual(r["training_rows"],1200)
        self.assertEqual(r["scheduled_windows"],5)
        self.assertEqual(set(r["models"]),set(v.MODELS))
        for m in r["models"].values():
            self.assertEqual(m["selected_known_only_costs"]["10"]["known"],20)
        self.assertEqual(r["paired_rank_ic_delta"]["paired_windows"],5)
    def test_cost_stats(self):
        r=v.stats([.2,-.1,0])
        self.assertAlmostEqual(r["profit_factor"],2)
        self.assertAlmostEqual(r["payoff_ratio"],2)
        self.assertAlmostEqual(r["win_rate"],1/3)
        self.assertIsNone(v.stats([])["mean_net"])
        self.assertIsNone(v.stats([.1])["profit_factor"])
    def test_matched_hash_and_rank(self):
        p=v.Matched(["a","b"])
        for i in range(10):
            p.receive("twse",str(i),"b","a",np.arange(15)+i,[.1,np.nan],["0.2"]*9)
        report={"totals":{"complete24":10,"finite_raw_label_5":10,"finite_raw_label_20":0},
                "complete24_signal_dates":1,"complete24_keyed_raw_feature_sha256":p.feature_sha.hexdigest()}
        days=p.finish(report)
        self.assertEqual(days[1].shape,(10,26))
        self.assertTrue(np.all(days[1][:,15:24]==0))
        self.assertTrue(np.isnan(days[1][:,25]).all())
        with self.assertRaisesRegex(ValueError,"MATCHED_PARITY"):
            p.finish({**report,"complete24_keyed_raw_feature_sha256":"0"*64})
    def test_duplicate_identity(self):
        p=v.Matched(["a","b"])
        args=("twse","2330","b","a",np.zeros(15),[.1,.2],["0"]*9)
        p.receive(*args)
        with self.assertRaisesRegex(ValueError,"MATCHED_ORDER"):
            p.receive(*args)
    def test_nonfinite_feature(self):
        p=v.Matched(["a","b"])
        with self.assertRaisesRegex(ValueError,"MATCHED_FINITE"):
            p.receive("twse","2330","b","a",np.zeros(15),[.1,.2],["NaN"]*9)

if __name__=="__main__":
    unittest.main()
