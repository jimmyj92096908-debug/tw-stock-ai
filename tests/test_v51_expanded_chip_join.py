import unittest
from datetime import date,timedelta
import numpy as np
from scripts.v51_expanded_chip_join import Join,verify_expanded,PINS,COUNTS
from scripts.v51_paired_ridge_research import Cohorts

class Expanded(unittest.TestCase):
    def test_lag_exact_session_no_future(self):
        cal=[(date(2025,1,1)+timedelta(days=i)).isoformat() for i in range(45)]
        c=Cohorts(cal)
        c.bars["twse","2330"]=np.full((45,3),100,dtype=np.int64)
        j=Join(c)
        j.window("twse","2330",cal[19],(100,200,300))
        j.window("twse","2330",cal[22],(200,100,0))
        for i in (19,20,21,22,23):
            r=["twse","2330",cal[i],[0.]*12]
            j.pair(r,r)
        self.assertEqual(j.dates["twse",0],{cal[19],cal[22]})
        self.assertEqual(j.dates["twse",1],{cal[20],cal[23]})
        self.assertNotIn(cal[21],j.dates["twse",1])
        r=j.report()
        self.assertEqual([s["joined_rows"] for s in r["scenarios"]],[2,2])
    def test_pin_drift(self):
        keys=("verified_repair_dates","arithmetic_rows","strict20_window_rows","strict20_window_dates","arithmetic_rows_sha256","strict20_windows_sha256")
        r={"markets":{m:dict(zip(keys,p)) for m,p in PINS.items()}}
        verify_expanded(r)
        r["markets"]["twse"]["strict20_window_rows"]+=1
        with self.assertRaises(ValueError):
            verify_expanded(r)
        self.assertEqual(sum(COUNTS),20702)
    def test_reject_duplicate_window(self):
        cal=[(date(2025,1,1)+timedelta(days=i)).isoformat() for i in range(30)]
        c=Cohorts(cal);c.bars["twse","2330"]=np.full((30,3),100,dtype=np.int64)
        j=Join(c)
        j.window("twse","2330",cal[19],(0,0,0))
        with self.assertRaises(ValueError):
            j.window("twse","2330",cal[19],(0,0,0))
