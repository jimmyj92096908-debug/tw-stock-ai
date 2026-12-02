import unittest
import numpy as np
from scripts.v74_frozen_research_models import (
    sha,unpack,score_ranked,make_record,verify_bundle,KEYS,COUNTS,SCHEMA,FEATURE_SHA)
from scripts import v71_cost_aware_payoff_research as reg

def record(h=5,m="logistic15"):
    if m=="logistic15":
        p={"horizon":h,"cut":"2024-07-01","mu":[0.]*15,"std":[1.]*15,
           "beta":[0.,1.]+[0.]*14,"offset":0.}
    else:
        d=15 if m=="linear15" else 135
        p={"horizon":h,"mode":m,"cutoff":"2024-07-01","lambda":reg.LAMBDA,
           "parameters":[[0.]*d,[1.]*d,[1.]+[0.]*(d-1),.01],"offset":.02}
    return {"horizon":h,"model":m,"parameters":p,"coefficient_sha256":sha(p),
            "sample_counts":dict(zip(COUNTS,[1000,60,"2024-06-28",1000,60,"2024-07-01","2024-12-31"]))}

def parent(r):
    return {"coefficient_sha256":r["coefficient_sha256"],**r["sample_counts"]}

def fixture():
    return np.linspace(-.9,.9,150).reshape(10,15)

class FrozenModels(unittest.TestCase):
    def test_logistic_score(self):
        p=score_ranked(record(),fixture())
        np.testing.assert_allclose(p,1/(1+np.exp(-fixture()[:,0])))
    def test_payoff_score(self):
        for m in ("linear15","quadratic135"):
            np.testing.assert_allclose(score_ranked(record(20,m),fixture()),fixture()[:,0]+.03)
    def test_bad_dimension(self):
        r=record()
        r["parameters"]["mu"].pop()
        with self.assertRaisesRegex(ValueError,"COEFFICIENT_SHAPE"):
            unpack(r["parameters"],r["model"],5)
    def test_bad_scale(self):
        r=record()
        r["parameters"]["std"][0]=0
        with self.assertRaisesRegex(ValueError,"MODEL_SCALE"):
            unpack(r["parameters"],r["model"],5)
    def test_digest_drift(self):
        r=record()
        r["parameters"]["offset"]=.1
        with self.assertRaisesRegex(ValueError,"COEFFICIENT_DIGEST"):
            score_ranked(r,fixture())
    def test_rank_range(self):
        for x in (np.ones((9,15)),np.ones((10,14)),np.full((10,15),2.),np.full((10,15),np.nan)):
            with self.assertRaisesRegex(ValueError,"RANKED_INPUT"):
                score_ranked(record(),x)
    def test_parent_parity(self):
        r=record()
        self.assertEqual(make_record(5,r["model"],r["parameters"],r["sample_counts"],[parent(r)]*2),r)
    def test_parent_mismatch(self):
        r=record()
        with self.assertRaisesRegex(ValueError,"COEFFICIENT_OR_TRAINING_DRIFT"):
            make_record(5,r["model"],r["parameters"],r["sample_counts"],
                        [parent(r),{**parent(r),"training_rows":999}])
    def bundle(self):
        records=[record(h,m) for h,m in sorted(KEYS)]
        prior={(r["horizon"],r["model"],y):parent(r) for r in records for y in (2025,2026)}
        obj={"schema":SCHEMA,"feature_sha256":FEATURE_SHA,"model_release":"BLOCKED",
             "trade_authorized":False,"research_only":True,"approved_training_rows":0,
             "extra_factor_count":0,"real_security_predictions_issued":0,"models":records}
        return obj,prior
    def test_six_models(self):
        obj,prior=self.bundle()
        self.assertEqual(len(verify_bundle(obj,prior)),6)
    def test_no_extra_factors(self):
        obj,prior=self.bundle()
        obj["extra_factor_count"]=10
        with self.assertRaisesRegex(ValueError,"BUNDLE_SCOPE"):
            verify_bundle(obj,prior)
    def test_no_release(self):
        obj,prior=self.bundle()
        obj["model_release"]="APPROVED"
        with self.assertRaisesRegex(ValueError,"BUNDLE_SCOPE"):
            verify_bundle(obj,prior)
    def test_missing_model(self):
        obj,prior=self.bundle()
        obj["models"].pop()
        with self.assertRaisesRegex(ValueError,"BUNDLE_MODELS"):
            verify_bundle(obj,prior)

if __name__=="__main__":
    unittest.main()
