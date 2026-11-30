import unittest
from datetime import date,timedelta
from array import array
from scripts.v51_factor_health_research import gate,replay_gate,factor_report
from scripts.v51_paired_ridge_research import Cohorts
from scripts.v51_adaptive_ridge_research import POLICIES

def window(i,score=.1,missing=0):
    base=date(2025,1,1)+timedelta(days=i*7)
    return {"signal":base.isoformat(),"exit":(base+timedelta(days=5)).isoformat(),
            "cohort_rows":1000,"missing_label_rows":missing,
            "models":{p:{"rank_ic_complete_case":score,"raw_gross":.02} for p in POLICIES}}

class FactorHealth(unittest.TestCase):
    def test_strict_maturity_and_future_mutation(self):
        w=[window(i) for i in range(7)]
        p=POLICIES[0]
        self.assertFalse(gate(w,w[5]["exit"],p)[0])
        self.assertTrue(gate(w,w[6]["signal"],p)[0])
        w[6]["models"][p]["rank_ic_complete_case"]=-1
        self.assertTrue(gate(w,w[6]["signal"],p)[0])
    def test_negative_and_missing_quality_fail_closed(self):
        p=POLICIES[0]
        signal=window(6)["signal"]
        self.assertEqual(gate([window(i,-.1) for i in range(6)],signal,p)[1],"NONPOSITIVE_RECENT_IC")
        w=[window(i) for i in range(6)]
        w[-1]["missing_label_rows"]=11
        self.assertEqual(gate(w,signal,p)[1],"INSUFFICIENT_IC_QUALITY")
    def test_no_current_outcome_selection_and_cash(self):
        p=POLICIES[0]
        w=[window(i) for i in range(8)]
        w[6]["missing_label_rows"]=1
        r=replay_gate(w,p)
        self.assertEqual(r["counts"]["active"],2)
        self.assertEqual(r["counts"]["active_unsettled_comparison_windows"],1)
        self.assertEqual(r["counts"]["complete_comparison_windows"],7)
        self.assertEqual(r["decisions"][0]["net_scenario"],0.)
        self.assertTrue(r["decisions"][6]["active"])
        self.assertNotIn("net_scenario",r["decisions"][6])
    def test_factor_constant_is_undefined(self):
        w=window(0)
        c=Cohorts([w["signal"]])
        a=array("d")
        for j in range(20):
            x=[float(j)]+[0.]*11
            a.extend(x+x+[j/100,j/100])
        c.days[0]=a
        r=factor_report(c,[w],5)
        self.assertAlmostEqual(r[0]["mean_rank_ic"],1.)
        self.assertIsNone(r[1]["mean_rank_ic"])
