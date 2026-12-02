import unittest
import numpy as np
from scripts.v71_cost_aware_payoff_research import (
    expand,fit,predict,calibration,select,samples,errors,evaluate,LAMBDA)
from scripts.v51_adaptive_ridge_research import net

class PayoffResearch(unittest.TestCase):
    def test_expansion(self):
        x=np.arange(15,dtype=float)[None,:]
        z=expand(x,"quadratic135")
        self.assertEqual(z.shape,(1,135))
        np.testing.assert_array_equal(z[:,:15],x)
        self.assertEqual(z[0,-1],196)
    def test_invalid_features(self):
        for x,mode in [(np.zeros((2,14)),"linear15"),(np.full((2,15),np.nan),"linear15"),(np.zeros((2,15)),"unknown")]:
            with self.assertRaisesRegex(ValueError,"FEATURE_INPUT"):
                expand(x,mode)
    def test_matches_direct_ridge(self):
        rng=np.random.default_rng(42)
        x=rng.normal(size=(150,15))
        y=rng.normal(size=150)
        for mode in ("linear15","quadratic135"):
            z=expand(x,mode)
            zz=(z-z.mean(0))/z.std(0)
            w=np.linalg.solve(zz.T@zz+LAMBDA*np.eye(z.shape[1]),zz.T@(y-y.mean()))
            np.testing.assert_allclose(predict(fit(x,y,mode),x,mode),zz@w+y.mean(),atol=1e-9)
    def test_constant_features(self):
        x=np.ones((100,15))
        y=np.linspace(-.1,.1,100)
        np.testing.assert_allclose(predict(fit(x,y,"quadratic135"),x,"quadratic135"),y.mean(),atol=1e-10)
    def test_nonlinear_signal(self):
        x=np.zeros((4000,15))
        x[:,0]=np.tile([-1.,0.,1.,0.],1000)
        y=x[:,0]**2*.2-.1
        linear=predict(fit(x,y,"linear15"),x,"linear15")
        quadratic=predict(fit(x,y,"quadratic135"),x,"quadratic135")
        self.assertLess(np.mean((quadratic-y)**2),np.mean((linear-y)**2))
    def test_calibration(self):
        p=np.array([-.1,.2])
        y=np.array([.1,.3])
        offset,base=calibration(p,y)
        self.assertAlmostEqual((p+offset).mean(),base)
    def test_thresholds(self):
        r=select(np.array([.02,.01,0.]+[-.1]*17))
        self.assertEqual(r["net_ge_2pct"].tolist(),[0])
        self.assertEqual(r["net_ge_1pct"].tolist(),[0,1])
        self.assertEqual(r["net_ge_0pct"].tolist(),[0,1,2])
    def test_abstention(self):
        r=select(np.full(20,-.1))
        self.assertEqual(len(r["net_ge_0pct"]),0)
        self.assertEqual(len(r["top_20"]),4)
    def test_mature_samples(self):
        a=np.zeros((20,17))
        a[:,15]=.1
        a[0,15]=np.nan
        x,y,idx=samples({i:a for i in range(100)},0,80,5)
        self.assertEqual(max(idx),74)
        self.assertEqual(len(y),75*19)
        np.testing.assert_allclose(y,net(.1,10))
    def test_errors(self):
        r=errors([.1,-.1],[.1,-.1],0.)
        self.assertEqual(r["mse"],0.)
        self.assertEqual(r["mse_skill_vs_constant"],1.)
    def test_invalid_calibration(self):
        with self.assertRaisesRegex(ValueError,"CALIBRATION_INPUT"):
            calibration([1.],[np.nan])
    def test_window_integration(self):
        a=np.zeros((20,17))
        a[:,0]=np.arange(20)
        a[:,15]=np.linspace(-.1,.1,20)
        a[-1,15]=np.nan
        model=(np.zeros(15),np.ones(15),np.array([.01]+[0.]*14),0.)
        calendar=[str(i) for i in range(6)]
        row={"signal_date":"0","exit_date":"5","cohort_rows":20,"cohort_missing":1,
             "groups":{k:{"selected":n} for k,n in (("top_5",1),("top_10",2),("top_20",4))}}
        parent={"window_records":[row],"scheduled_windows":1,"probability_metrics":{"rows":19},
                "groups":row["groups"]}
        r=evaluate({0:a},calendar,5,"linear15",model,0.,0.,0,6,parent)
        self.assertEqual(r["groups"]["top_5"]["missing"],1)
        self.assertEqual(r["groups"]["top_5"]["known"],0)
        self.assertEqual(r["return_prediction_errors"]["rows"],19)
        row["cohort_missing"]=0
        with self.assertRaisesRegex(ValueError,"V70_COHORT_PARITY"):
            evaluate({0:a},calendar,5,"linear15",model,0.,0.,0,6,parent)

if __name__=="__main__":
    unittest.main()
