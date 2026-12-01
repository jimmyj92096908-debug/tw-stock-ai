import unittest
import numpy as np
from scripts.v51_mops_candidate_freeze import pack_model,score_ranked,check_risk
class CandidateFreeze(unittest.TestCase):
    def setUp(self):
        self.calendar=[f"session-{i:02}" for i in range(22)]
        self.days={0:np.zeros((2,17)),1:np.zeros((1,17)),2:np.zeros((1,17))}
        self.model=(np.zeros(15),np.ones(15),np.ones(15),.1,3,2)
    def test_mature_only(self):
        r=pack_model(self.model,self.days,self.calendar)
        self.assertEqual(r["last_training_exit"],self.calendar[21])
        self.assertEqual(r["training_rows"],3)
    def test_training_count_drift(self):
        with self.assertRaises(ValueError):
            pack_model((*self.model[:4],4,3),self.days,self.calendar)
    def test_score_and_tamper(self):
        r=pack_model(self.model,self.days,self.calendar)
        self.assertAlmostEqual(float(score_ranked(r,np.ones((1,15)))[0]),15.1)
        r["intercept"]=.2
        with self.assertRaisesRegex(ValueError,"MODEL_DIGEST"):
            score_ranked(r,np.ones((1,15)))
    def test_invalid_std(self):
        with self.assertRaises(ValueError):
            pack_model((self.model[0],np.zeros(15),*self.model[2:]),self.days,self.calendar)
    def test_bad_risk_report(self):
        with self.assertRaisesRegex(ValueError,"RISK_REPORT_PROVENANCE"):
            check_risk({})
