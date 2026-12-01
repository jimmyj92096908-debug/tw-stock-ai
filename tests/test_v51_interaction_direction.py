import unittest
import copy
import numpy as np
from scripts import v51_interaction_direction as d

class InteractionDirection(unittest.TestCase):
    def test_features_only(self):
        a=np.arange(34,dtype=float).reshape(2,17)/34
        a[0,15]=float("nan")
        b=d.augment(a)
        np.testing.assert_array_equal(b[:,:17],a)
        self.assertEqual(b.shape,(2,27))
        for col,(i,j) in enumerate(d.TERMS,17):
            np.testing.assert_array_equal(b[:,col],a[:,i]*a[:,j])
        a[:,15:]*=-100
        np.testing.assert_array_equal(d.augment(a)[:,17:],b[:,17:])

    def test_invalid_features(self):
        with self.assertRaisesRegex(ValueError,"INTERACTION_INPUT"):
            d.augment(np.zeros((2,16)))
        a=np.zeros((2,17));a[0,0]=float("nan")
        with self.assertRaisesRegex(ValueError,"INTERACTION_INPUT"):
            d.augment(a)

    def fixture(self):
        r=dict(horizon=5,training_rows=2000,training_dates=80,last_training_exit="2024-12-31",
            calibration_windows=37,calibration_last_exit="2025-12-26",calibration_labeled_rows=1000,
            calibration_missing_labels=0,test_windows=2,test_first_signal="2026-01-02",test_last_exit="2026-01-20",
            test_labeled_rows=200,test_missing_labels=0,calibration_base_up_fraction=.4,
            brier_skill=.01,mean_window_auc=.51,pooled_auc=.51,log_loss_improvement=.001,
            window_diagnostics=[dict(signal_date="2026-01-02",exit_date="2026-01-09",labeled=100,missing=0,brier_improvement=.01),
                               dict(signal_date="2026-01-12",exit_date="2026-01-20",labeled=100,missing=0,brier_improvement=.02)])
        return r

    def test_pair_and_leave_one_out(self):
        a=self.fixture();b=copy.deepcopy(a)
        b["window_diagnostics"][0]["brier_improvement"]+=.01
        b["window_diagnostics"][1]["brier_improvement"]-=.005
        r=d.compare(a,b)
        self.assertEqual(r["windows_beating_linear"],1)
        self.assertAlmostEqual(r["mean_window_brier_improvement_over_linear"],.0025)
        self.assertAlmostEqual(r["leave_one_window_out_mean_delta_range"][0],-.005)
        b["window_diagnostics"][0]["labeled"]+=1
        with self.assertRaisesRegex(ValueError,"INTERACTION_WINDOW_IDENTITY"):
            d.compare(a,b)

    def test_prior_parity(self):
        a=self.fixture()
        prior={"status":"DIRECT_DIRECTION_CLASSIFICATION_RESEARCH_COMPLETE","keyed_feature_sha256":d.FEATURE_SHA,
            "research_rows":1005064,"model_release":"BLOCKED","true_prospective_holdout":False,
            "results":[{"model":"technical_chip15",**a}]}
        d.verify_prior(prior,5,a)
        b=copy.deepcopy(a);b["pooled_auc"]+=.01
        with self.assertRaisesRegex(ValueError,"INTERACTION_PRIOR_METRICS"):
            d.verify_prior(prior,5,b)
