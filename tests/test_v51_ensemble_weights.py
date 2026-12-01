import unittest
import numpy as np
from scripts import v51_ensemble_weights as e

class EnsembleWeights(unittest.TestCase):
    def test_simplex(self):
        w=np.stack(list(e.candidates()))
        self.assertEqual(w.shape,(1001,5))
        self.assertTrue(np.all(w>=0))
        np.testing.assert_allclose(w.sum(axis=1),1)
        self.assertEqual(len(np.unique(w,axis=0)),1001)

    def test_constant_fallback(self):
        p=np.tile([.5,.9,.9,.9,.9],(2,1))
        y=np.array([0.,1.])
        w,loss,n=e.optimize([(p,y)]*5)
        np.testing.assert_allclose(w,[1,0,0,0,0])
        self.assertAlmostEqual(loss,.25)

    def test_use_informative_branch(self):
        p=np.array([[.5,.1,.5,.5,.5],[.5,.9,.5,.5,.5]])
        w,loss,n=e.optimize([(p,np.array([0.,1.]))]*5)
        np.testing.assert_allclose(w,[0,1,0,0,0])
        self.assertAlmostEqual(loss,.01)

    def test_tie_and_equal_window(self):
        p=np.full((2,5),.5)
        w,_,_=e.optimize([(p,np.array([0.,1.]))]*5)
        np.testing.assert_allclose(w,[1,0,0,0,0])
        # Three small windows prefer constant, two very large windows prefer branch.
        # Equal-window optimum differs from pooled-stock optimum.
        a=np.tile([.2,.8,.8,.8,.8],(2,1))
        b=np.tile([.2,.8,.8,.8,.8],(200,1))
        w,_,_=e.optimize([(a,np.zeros(2))]*3+[(b,np.ones(200))]*2)
        self.assertAlmostEqual(w[0],.7)

    def test_invalid(self):
        p=np.full((2,5),.5)
        with self.assertRaisesRegex(ValueError,"ENSEMBLE_VALIDATION_WINDOWS"):
            e.optimize([(p,np.array([0.,1.]))])
        p[0,0]=float("nan")
        with self.assertRaisesRegex(ValueError,"ENSEMBLE_VALIDATION"):
            e.optimize([(p,np.array([0.,1.]))]*5)
