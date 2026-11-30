import unittest
import numpy as np
from datetime import date,timedelta
from scripts.v51_earnings_yield_research import substitute,compare
from scripts.v51_missing_aware_research import transform

class EarningsYield(unittest.TestCase):
    def test_signed_ep_and_quarantine(self):
        a=np.ones((6,23))
        a[:,16]=[10,-5,0,10,10,np.nan]
        a[:,18]=[10,np.nan,np.nan,np.nan,2,np.nan]
        z,c=substitute(a,np.full(6,1000000,dtype=np.int64))
        self.assertEqual(c["ep_numeric"],3)
        self.assertEqual(c["nonpositive_eps_recovered"],2)
        self.assertEqual(c["positive_eps_original_pe_missing"],1)
        self.assertEqual(c["original_pe_disagrees_with_authenticated_close"],1)
        np.testing.assert_allclose(z[:3,18],[2/3,-2/3,0])
        np.testing.assert_array_equal(z[:,24],[0,0,0,1,1,1])
        self.assertTrue(np.isnan(a[1,18]))
    def test_same_cohort_and_labels(self):
        rng=np.random.default_rng(4)
        original={}
        alternate={}
        for i in range(0,150,5):
            x=rng.uniform(.1,1,(200,21))
            x[:,16]=rng.uniform(-1,1,200)
            x[:,18]=np.where(x[:,16]>0,100/x[:,16],np.nan)
            y=rng.normal(0,.03,200)
            a=np.column_stack((x,y,y))
            original[i]=np.column_stack((transform(x),y,y))
            alternate[i],_=substitute(a,np.full(200,1000000,dtype=np.int64))
        cal=[(date(2024,1,1)+timedelta(days=i)).isoformat() for i in range(160)]
        r=compare(original,alternate,cal,100,150,5)
        self.assertEqual(r["scheduled_windows"],5)
        self.assertEqual({v["complete_windows"] for v in r["models"].values()},{5})
        alternate[100][0,27]=np.nan
        with self.assertRaisesRegex(ValueError,"LABEL_DRIFT"):
            compare(original,alternate,cal,100,150,5)
