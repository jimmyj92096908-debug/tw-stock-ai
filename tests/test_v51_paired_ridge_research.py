import unittest
from datetime import date,timedelta
from array import array
import numpy as np
from scripts.v51_paired_ridge_research import Cohorts,fit,evaluate,ic

class PairedRidge(unittest.TestCase):
    def fixture(self):
        c=Cohorts([(date(2024,1,1)+timedelta(days=i)).isoformat() for i in range(160)])
        for i in range(150):
            a=array("d")
            for j in range(20):
                x=[float(j)]+[0.]*11
                a.extend(x+x+[j/100,j/100])
            c.days[i]=a
        return c
    def test_purge_and_no_future_fit(self):
        c=self.fixture()
        a=fit(c,100,20,0)
        self.assertEqual(a[-2:],(1600,80))
        for i in range(80,150):
            c.matrix(i)[:,24:]=-.9
        b=fit(c,100,20,0)
        np.testing.assert_array_equal(a[2],b[2])
    def test_rank_full_cohort_missing_label(self):
        c=self.fixture()
        model=fit(c,100,5,0)
        c.matrix(100)[-1,24]=float("nan")
        r=evaluate(c,100,140,5,0,model)
        self.assertEqual(r["counts"]["selected_missing_label_rows"],1)
        self.assertEqual(r["counts"]["incomplete_cohort_windows"],1)
        self.assertEqual(r["counts"]["complete_cohort_windows"],5)
        self.assertAlmostEqual(r["mean_complete_case_spearman_ic"],1.)
    def test_label_next_open_and_missing_path(self):
        c=Cohorts([(date(2024,1,1)+timedelta(days=i)).isoformat() for i in range(25)])
        for i,d in enumerate(c.calendar):
            if i!=10:
                c.price(["twse","2330",d,"1000000,1100000,900000,1100000,1000"])
        r=["twse","2330",c.calendar[0],[0.]*12]
        c.pair(r,r)
        self.assertAlmostEqual(c.matrix(0)[0,24],.1)
        self.assertTrue(np.isnan(c.matrix(0)[0,25]))
        self.assertIsNone(ic(np.ones(20),np.arange(20)))
