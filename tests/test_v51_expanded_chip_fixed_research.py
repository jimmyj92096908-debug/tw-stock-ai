import unittest
from datetime import date,timedelta
import numpy as np
from scripts.v51_expanded_chip_fixed_research import Panel,train_digest
from scripts.v51_expanded_chip_join import Join
from scripts.v51_paired_ridge_research import Cohorts
from scripts.v51_integrated_ridge_research import cross_rank

class FixedResearch(unittest.TestCase):
    def calendar(self,n):
        return [(date(2025,1,1)+timedelta(days=i)).isoformat() for i in range(n)]
    def test_callback_lag_and_no_mutation(self):
        cal=self.calendar(30)
        c=Cohorts(cal)
        c.bars["twse","2330"]=np.full((30,3),100,dtype=np.int64)
        p=Panel(cal)
        j=Join(c,on_lag1=p.receive)
        j.window("twse","2330",cal[19],(100,0,-100))
        for i in (19,20,21):
            r=["twse","2330",cal[i],[0.]*12]
            j.pair(r,r)
        self.assertEqual(p.counts["twse","rows"],1)
        self.assertEqual(set(p.groups),{20})
        self.assertEqual(p.sha.hexdigest(),j.sha[1].hexdigest())
        with self.assertRaises(ValueError):
            p.receive("twse","2330",cal[21],cal[19],np.zeros(15),(0.,0.))
    def test_latest_digest_ignores_unmatured_labels(self):
        rng=np.random.default_rng(42)
        cal=self.calendar(100)
        days={i:np.column_stack((cross_rank(rng.normal(size=(30,15))),rng.normal(size=(30,2))/20)) for i in range(100)}
        a=train_digest(days,cal,100,20,list(range(15)))
        self.assertEqual(a["last_training_signal"],cal[79])
        self.assertEqual(a["last_training_exit"],cal[99])
        for i in range(80,100):
            days[i][:,15:]=100.
        self.assertEqual(a,train_digest(days,cal,100,20,list(range(15))))
    def test_pin_rejects_missing_data(self):
        p=Panel(self.calendar(30))
        with self.assertRaises(ValueError):
            p.finish({"scenarios":[{"lag_reference_sessions":1,"joined_rows":0,"common_market_dates":0,"either_market_dates":0,"keyed_feature_sha256":""}]})
