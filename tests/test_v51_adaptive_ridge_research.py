import unittest
from array import array
from datetime import date,timedelta
import numpy as np
from scripts.v51_paired_ridge_research import Cohorts,fit
from scripts.v51_adaptive_ridge_research import Moments,compare,net

class Adaptive(unittest.TestCase):
    def fixture(self):
        c=Cohorts([(date(2024,1,1)+timedelta(days=i)).isoformat() for i in range(420)])
        for i in range(410):
            a=array("d")
            for j in range(20):
                x=[j/20,(i%17)/17]+[0.]*10
                y=j/100+(i%7)/100
                a.extend(x+x+[y,y])
            c.days[i]=a
        return c
    def test_prefix_matches_original_and_rolling(self):
        c=self.fixture()
        m=Moments(c,20)
        a=m.fit(350)
        b=fit(c,350,20,12)
        np.testing.assert_allclose(a[2],b[2],atol=1e-10)
        self.assertEqual(a[-2:],b[-2:])
        self.assertEqual(m.fit(350,252)[-2:],(5040,252))
    def test_future_mutation_cannot_change_fit(self):
        c=self.fixture()
        a=Moments(c,20).fit(350,252)
        for i in range(330,410):
            c.matrix(i)[:,24:]=-.9
        b=Moments(c,20).fit(350,252)
        np.testing.assert_array_equal(a[2],b[2])
    def test_missing_labels_and_costs(self):
        c=self.fixture()
        c.matrix(350)[-1,24]=float("nan")
        r=compare(c,350,390,5,Moments(c,5))
        for v in r["models"].values():
            self.assertEqual(v["counts"]["incomplete_cohort_windows"],1)
            self.assertEqual(v["counts"]["complete_cohort_windows"],5)
            self.assertEqual(v["counts"]["selected_missing_label_rows"],1)
            ns=[s["mean_net_scenario_return"] for s in v["cost_scenarios"]]
            self.assertTrue(ns[0]>ns[1]>ns[2])
        self.assertLess(net(0,0),0)
