import unittest
from datetime import date,timedelta
import numpy as np
from scripts.v51_missing_nonlinear_research import expand,fit_quadratic,compare,sensitivity
from scripts.v51_missing_aware_research import transform

class JointNonlinear(unittest.TestCase):
    def fixture(self):
        rng=np.random.default_rng(42)
        days={}
        for i in range(0,150,5):
            x=rng.uniform(-1,1,(160,21))
            x[:40,15]=np.nan
            z=transform(x)
            y=.2*z[:,0]*z[:,21]
            days[i]=np.column_stack((z,y,y))
        return days
    def test_width_and_maturity(self):
        days=self.fixture()
        self.assertEqual(expand(days[0][:,:21]).shape,(160,252))
        self.assertEqual(expand(days[0][:,:27]).shape,(160,405))
        a=fit_quadratic(days,100,20,27)
        self.assertEqual(a[-2:],(2560,16))
        for i in range(80,150,5):
            days[i][:,27:]=-.9
        b=fit_quadratic(days,100,20,27)
        np.testing.assert_array_equal(a[2],b[2])
    def test_common_cohort_and_sensitivity(self):
        days=self.fixture()
        days[100][0,27]=np.nan
        cal=[(date(2024,1,1)+timedelta(days=i)).isoformat() for i in range(160)]
        r=compare(days,cal,100,150,5)
        self.assertEqual(r["scheduled_windows"],5)
        for m in r["models"].values():
            self.assertEqual(m["counts"]["prediction_rows"],800)
            self.assertEqual(m["counts"]["missing_labels"],1)
            self.assertEqual(m["counts"]["complete_windows"],4)
        for p in r["paired_date_sensitivity"]:
            self.assertEqual(p["net_scenario_delta"]["paired_windows"],4)
    def test_leave_one_date_out(self):
        r=sensitivity([.1,-.2,.4])
        self.assertAlmostEqual(r["mean_delta"],.1)
        np.testing.assert_allclose(r["leave_one_date_out_mean_range"],[-.05,.25])
        self.assertIsNone(sensitivity([.1])["leave_one_date_out_mean_range"])
        self.assertIsNone(sensitivity([])["mean_delta"])
