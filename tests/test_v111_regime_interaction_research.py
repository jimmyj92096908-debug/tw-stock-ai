from copy import deepcopy
import unittest
import numpy as np
from scripts import v111_regime_interaction_research as d
from tests.test_v111_baseline_market_research import CAL

def block(i,market=0):
    a=np.zeros((12,23))
    a[:,0]=(np.arange(12)-5.5)/6
    a[:,1]=np.sin(np.arange(12))
    k=(i+market)%4
    flags=[float(j<k) for j in range(3)]
    a[:,[16,18,20]]=flags
    a[:,[15,17,19]]=[k-1,k,k+1]
    regime=2*k/3-1
    a[:,21]=.2*regime*a[:,0]+.01*a[:,1]
    a[:,22]=.3*regime*a[:,0]+.01*a[:,1]
    return a

class Interaction(unittest.TestCase):
    def test_design_exact_and_no_label_use(self):
        a=block(3)
        x=d.design(a)
        self.assertEqual(x.shape,(12,36))
        np.testing.assert_array_equal(x[:,21:],a[:,:15])
        z=block(0)
        np.testing.assert_array_equal(d.design(z)[:,21:],-z[:,:15])
        a[:,21:]=np.nan
        np.testing.assert_array_equal(d.design(a),x)
        a[:,16]=.5
        with self.assertRaisesRegex(ValueError,"REGIME_FLAGS"):d.design(a)

    def test_streaming_fit_matches_dense_and_reverses_rank(self):
        train=[block(i) for i in range(80)]
        fit,regimes=d.fit_regime(train,5)
        self.assertEqual(sum(regimes.values()),960)
        a=np.concatenate(train);x=d.design(a);y=a[:,21]
        mu=x.mean(axis=0);sd=x.std(axis=0);sd=np.where(sd<1e-10,1.,sd)
        z=(x-mu)/sd;w=np.linalg.solve(z.T@z+2*np.eye(36),z.T@(y-y.mean()))
        for k in (0,3):
            test=block(k);expect=(d.design(test)-mu)/sd@w+y.mean()
            np.testing.assert_allclose(d.predict(test,fit,True),expect,atol=1e-10,rtol=1e-9)
        self.assertLess(d.predict(block(0),fit,True)[-1],d.predict(block(0),fit,True)[0])
        self.assertGreater(d.predict(block(3),fit,True)[-1],d.predict(block(3),fit,True)[0])

    def test_market_context_and_single_regime_rejected(self):
        a=block(0);a[0,15]=100
        with self.assertRaisesRegex(ValueError,"MARKET_DATE_CONTEXT"):d.group_regime(a)
        with self.assertRaisesRegex(ValueError,"INSUFFICIENT_REGIMES"):d.fit_regime([block(0)],5)

    def test_evaluation_no_missing_label_reselection(self):
        a=block(3);a[-1,21]=np.nan
        r,ix=d.evaluate(a,np.arange(12,dtype=float),5)
        self.assertEqual(ix.tolist(),[11,10,9])
        self.assertEqual(r["selected_known"],2)
        self.assertIsNone(r["complete_selected_mean_net"]["25"])

    def test_date_weight_and_numeric_noise(self):
        rows=[{"date":"a","regime":"STRONG","base15":{"x":0},"regime36":{"x":1}},
              {"date":"a","regime":"WEAK","base15":{"x":0},"regime36":{"x":3}},
              {"date":"b","regime":"WEAK","base15":{"x":0},"regime36":{"x":0}},
              {"date":"c","regime":"MIXED","base15":{"x":None},"regime36":{"x":1}}]
        z=d.paired(rows,lambda r:r["x"])
        self.assertEqual(z["market_windows"]["count"],3)
        self.assertEqual(z["equal_date_weight"]["count"],2)
        self.assertEqual(z["equal_date_weight"]["mean"],1)
        self.assertEqual(d.stats([1e-15,-1e-15])["approximately_zero"],2)

    def test_matched_replay_and_purge(self):
        days={(i,m):block(i,j) for i in range(1,len(CAL)) for j,m in enumerate(d.c.MARKETS)}
        old={"year":"fixture","horizon":20,**d.c.compare(days,CAL,140,270,20)}
        z=d.compare(days,CAL,140,270,20,old)
        self.assertTrue(z["baseline_window_replay_verified"])
        self.assertEqual(z["last_training_exit"],CAL[139])
        self.assertEqual(z["model_fit_runs"],2)
        self.assertGreater(z["regime36_mean_rank_ic"],z["base15_mean_rank_ic"])
        bad=deepcopy(old);bad["models"]["base15"]["windows"][0]["rows"]+=1
        with self.assertRaisesRegex(ValueError,"BASE_WINDOW_PARITY"):d.compare(days,CAL,140,270,20,bad)
        bad=deepcopy(old);bad["last_training_exit"]=CAL[140]
        with self.assertRaisesRegex(ValueError,"SPLIT_PARITY"):d.compare(days,CAL,140,270,20,bad)

if __name__=="__main__":unittest.main()
