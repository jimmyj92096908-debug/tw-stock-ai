import unittest
from datetime import date,timedelta
import numpy as np
from scripts.v51_daily_chip_research import normalize,fit,compare,Join
from scripts.v51_paired_ridge_research import Cohorts
from scripts.v51_integrated_ridge_research import cross_rank

class DailyChipResearch(unittest.TestCase):
    def test_strict_volume_and_no_future(self):
        a=np.full((30,3),100,dtype=np.int64)
        self.assertEqual(normalize(a,19,(100,-200,0)),(.05,-.1,0.))
        a[20:]=0
        self.assertEqual(normalize(a,19,(100,-200,0)),(.05,-.1,0.))
        a[3,2]=0
        self.assertIsNone(normalize(a,19,(100,-200,0)))
        self.assertIsNone(normalize(a,18,(100,-200,0)))
    def test_join_and_conservation(self):
        cal=[(date(2025,1,1)+timedelta(days=i)).isoformat() for i in range(30)]
        c=Cohorts(cal);c.bars["twse","2330"]=np.full((30,3),100,dtype=np.int64)
        j=Join(c)
        j.window("twse","2330",cal[19],(100,200,0))
        j.window("twse","2330",cal[20],(100,200,0))
        j.window("twse","9999",cal[19],(100,200,0))
        r=["twse","2330",cal[19],[0.]*12]
        j.pair(r,r)
        days,meta=j.finish()
        self.assertFalse(days)
        self.assertEqual(meta["small_cohort_excluded_rows"],1)
        self.assertEqual(meta["join_counts"]["twse"]["normalized_without_technical_pair"],1)
    def test_purge_and_common_schedule(self):
        rng=np.random.default_rng(9)
        days={}
        for i in range(100):
            x=cross_rank(rng.normal(size=(30,15)))
            y=rng.normal(size=30)/20
            days[i]=np.column_stack((x,y,y))
        cal=[(date(2025,1,1)+timedelta(days=i)).isoformat() for i in range(110)]
        m=fit(days,75,5,list(range(15)))
        self.assertEqual(m[-2:],(2100,70))
        for i in range(70,100):
            days[i][:,15:]=1.
        np.testing.assert_array_equal(m[2],fit(days,75,5,list(range(15)))[2])
        r=compare(days,cal,75,100,5)
        self.assertEqual(r["scheduled_windows"],4)
        self.assertEqual({v["prediction_rows"] for v in r["models"].values()},{120})
