import unittest
from datetime import date,timedelta
import numpy as np
from scripts.v51_nonlinear_factor_research import expand,fit_quadratic,predict,ensemble,evaluate

class Nonlinear(unittest.TestCase):
    def fixture(self):
        rng=np.random.default_rng(42)
        days={}
        for i in range(0,160,5):
            x=rng.uniform(-1,1,(160,21))
            y=.2*x[:,0]*x[:,1]
            days[i]=np.column_stack((x,y,y))
        return days
    def test_quadratic_learns_interaction_and_purges_future(self):
        days=self.fixture()
        a=fit_quadratic(days,100,20)
        self.assertEqual(a[-2:],(2560,16))
        self.assertEqual(len(a[2]),252)
        test=days[100]
        self.assertGreater(np.corrcoef(predict(expand(test[:,:21]),a),test[:,22])[0,1],.95)
        for i in range(80,160,5):
            days[i][:,21:]=-.9
        b=fit_quadratic(days,100,20)
        np.testing.assert_array_equal(a[2],b[2])
    def test_ensemble_rank_invariance_and_ties(self):
        a=np.array([1.,2.,3.,3.])
        b=np.array([4.,3.,2.,1.])
        np.testing.assert_array_equal(ensemble(a,b),ensemble(a*10+5,b*2))
        np.testing.assert_array_equal(ensemble(np.ones(4),np.ones(4)),np.zeros(4))
        with self.assertRaises(ValueError):
            ensemble(a,np.array([np.nan]*4))
    def test_shared_schedule_and_missing_outcomes(self):
        days=self.fixture()
        calendar=[(date(2024,1,1)+timedelta(days=i)).isoformat() for i in range(160)]
        days[100][0,21]=np.nan
        r=evaluate(days,calendar,100,150,5)
        self.assertEqual(r["scheduled_windows"],5)
        for m in r["models"].values():
            self.assertEqual(m["counts"]["prediction_rows"],800)
            self.assertEqual(m["counts"]["missing_labels"],1)
            self.assertEqual(m["counts"]["complete_windows"],4)
            self.assertEqual(m["counts"]["incomplete_windows"],1)
        with self.assertRaises(ValueError):
            expand(np.ones((3,20)))
