import unittest
import numpy as np
from scripts import v51_probability_calibration as p

class ProbabilityCalibration(unittest.TestCase):
    def test_purged_nonoverlap(self):
        days={i:None for i in range(100)}
        self.assertEqual(p.schedule(days,10,30,5),[10,16,22])
        self.assertEqual(p.schedule(days,30,80,20),[30,51])
        self.assertTrue(all(i+5<30 for i in p.schedule(days,10,30,5)))

    def test_calibration_smoothing_and_ties(self):
        x=np.repeat(np.arange(10),200)
        y=(x>=5).astype(float)
        edges,prob,base,n=p.calibrate(x,y)
        self.assertTrue(np.all((prob>0)&(prob<1)))
        self.assertEqual(sum(n),len(x))
        self.assertAlmostEqual(base,.5)
        self.assertLess(p.metrics(p.predict(edges,prob,x),y)["brier"],.25)
        edges,prob,base,n=p.calibrate(np.zeros(2000),y)
        self.assertEqual(len(edges),0)
        self.assertAlmostEqual(prob[0],.5)

    def test_metrics_and_invalid(self):
        r=p.metrics([.25,.75],[0,1])
        self.assertAlmostEqual(r["brier"],.0625)
        self.assertAlmostEqual(r["ece_10_fixed_probability_bins"],.25)
        self.assertAlmostEqual(r["accuracy_at_0_5"],1)
        for x,y in [([0,1],[0,1]),([.5],[2]),([float("nan")],[1])]:
            with self.assertRaises(ValueError):
                p.metrics(x,y)

    def test_collect_missing_labels_keeps_prediction_cohort(self):
        a=np.zeros((3,17))
        a[:,0]=[1,2,3]
        a[:,15]=[.01,float("nan"),-.01]
        model=(np.zeros(1),np.ones(1),np.ones(1),0.,1,1)
        x,y,missing=p.collect({0:a},[0],model,5,[0])
        self.assertEqual(x.tolist(),[1.,3.])
        self.assertEqual(y.tolist(),[1.,0.])
        self.assertEqual(missing,1)

    def test_calibration_rejects_small_and_one_class(self):
        for x,y in [(np.zeros(20),np.zeros(20)),(np.zeros(2000),np.ones(2000))]:
            with self.assertRaisesRegex(ValueError,"CALIBRATION_SAMPLE"):
                p.calibrate(x,y)
