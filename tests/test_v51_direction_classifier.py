import unittest
import numpy as np
from scripts import v51_direction_classifier as d
from scripts.v51_probability_calibration import scores

class DirectionClassifier(unittest.TestCase):
    def test_auc_ties_and_reverse(self):
        self.assertEqual(d.auc([1,2,3,4],[0,0,1,1]),1.)
        self.assertEqual(d.auc([4,3,2,1],[0,0,1,1]),0.)
        self.assertEqual(d.auc([1,1,1,1],[0,0,1,1]),.5)
        self.assertIsNone(d.auc([1,2],[1,1]))

    def test_calibration_intercept(self):
        p=np.tile([-1.,1.],1000)
        y=np.tile([0,0,0,1],500)
        off,base=d.intercept_offset(p,y)
        self.assertAlmostEqual(d.sigmoid(p+off).mean(),base,places=12)
        self.assertLess(off,0)
        self.assertTrue(np.all((d.sigmoid(p+off)>0)&(d.sigmoid(p+off)<1)))

    def test_fit_purged_and_predict(self):
        days={}
        for i in range(80):
            a=np.zeros((20,17))
            a[:,0]=np.linspace(-1,1,20)
            a[:,15]=a[:,0]
            days[i]=a
        model,last,it=d.fit_direction(days,75,5,[0])
        self.assertEqual(last,69)
        self.assertEqual(model[-2:],(1400,70))
        p=scores(model,days[0],[0])
        self.assertGreater(p[-1],p[0])
        self.assertEqual(d.auc(p,(days[0][:,15]>0).astype(float)),1.)
        for i in range(70,80):
            days[i][:,15]*=-1
        other,_,_=d.fit_direction(days,75,5,[0])
        np.testing.assert_array_equal(model[2],other[2])

    def test_missing_and_one_class_fail(self):
        with self.assertRaisesRegex(ValueError,"DIRECTION_TRAINING_DATES"):
            d.fit_direction({},100,5,[0])
        with self.assertRaisesRegex(ValueError,"DIRECTION_CALIBRATION_SAMPLE"):
            d.intercept_offset(np.zeros(2000),np.zeros(2000))

    def test_sigmoid_finite(self):
        p=d.sigmoid(np.array([-1000.,0.,1000.]))
        self.assertTrue(np.all((p>0)&(p<1)))
        self.assertEqual(p[1],.5)
