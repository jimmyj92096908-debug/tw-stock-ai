import unittest
import numpy as np
from scripts.v70_net_win_classification import (
    sigmoid,target,fit_logistic,logits,calibrate_offset,select,samples,
    summarize_group,empty_stats,evaluate)
from scripts.v68_partial_position_research import position_stats

class NetWinClassification(unittest.TestCase):
    def test_cost_target(self):
        self.assertEqual(target([-.01,0,.001,.1]).tolist(),[0.,0.,0.,1.])
    def test_invalid_target(self):
        for y in ([-1],[np.nan],[np.inf]):
            with self.assertRaisesRegex(ValueError,"TARGET_INPUT"):
                target(y)
    def test_sigmoid_finite(self):
        p=sigmoid([-1000,0,1000])
        self.assertTrue(np.all((p>0)&(p<1)))
        self.assertEqual(p[1],.5)
    def test_fit_direction(self):
        x=np.arange(100,dtype=float).reshape(-1,1)
        y=(x[:,0]>=50).astype(float)
        m=fit_logistic(x,y)
        self.assertGreater(logits(m,x)[-1],logits(m,x)[0])
        self.assertTrue(np.isfinite(m[2]).all())
    def test_constant_feature(self):
        m=fit_logistic(np.ones((100,2)),np.array([0.]*70+[1.]*30))
        np.testing.assert_allclose(sigmoid(logits(m,np.ones((2,2)))),.3,atol=1e-8)
    def test_single_class_rejected(self):
        with self.assertRaisesRegex(ValueError,"FIT_INPUT"):
            fit_logistic(np.ones((10,2)),np.ones(10))
    def test_calibration_preserves_rank(self):
        z=np.linspace(-2,2,100)
        offset,base=calibrate_offset(z,np.array([0.]*70+[1.]*30))
        self.assertAlmostEqual(base,.3)
        p=sigmoid(z+offset)
        self.assertAlmostEqual(p.mean(),.3)
        self.assertTrue(np.all(np.diff(p)>0))
    def test_calibration_single_class(self):
        with self.assertRaisesRegex(ValueError,"CALIBRATION_INPUT"):
            calibrate_offset([0,1],[1,1])
    def test_select_no_forced_trades(self):
        r=select(np.full(20,.4))
        self.assertEqual(len(r["top_5"]),1)
        self.assertEqual(len(r["top_10"]),2)
        self.assertEqual(len(r["top_20"]),4)
        self.assertEqual(len(r["p_ge_80"]),0)
        self.assertEqual(len(r["p_ge_60"]),0)
    def test_threshold_boundary(self):
        r=select(np.array([.8,.7,.6]+[.2]*17))
        self.assertEqual(r["p_ge_80"].tolist(),[0])
        self.assertEqual(r["p_ge_70"].tolist(),[0,1])
        self.assertEqual(r["p_ge_60"].tolist(),[0,1,2])
    def test_empty_group(self):
        r=summarize_group([empty_stats(),empty_stats()])
        self.assertEqual(r["active_windows"],0)
        self.assertIsNone(r["known_only_net_win_fraction"])
    def test_missing_not_replaced(self):
        a=summarize_group([empty_stats(),position_stats([.1,np.nan],[0,1],10)])
        self.assertEqual((a["active_windows"],a["scheduled_windows"],a["missing"]),(1,2,1))
    def test_maturity_boundary(self):
        a=np.zeros((20,17))
        a[:,15]=np.linspace(-.1,.1,20)
        days={i:a for i in range(100)}
        x,y,idx=samples(days,0,80,5)
        self.assertEqual(max(idx),74)
        self.assertEqual(len(y),1500)
        self.assertEqual(x.shape,(1500,15))
    def test_calibration_period_no_earlier_rows(self):
        a=np.zeros((20,17))
        a[:,16]=np.linspace(-.1,.1,20)
        x,y,idx=samples({i:a for i in range(200)},100,190,20)
        self.assertEqual((min(idx),max(idx)),(100,169))
        self.assertEqual(len(y),1400)

if __name__=="__main__":
    unittest.main()
