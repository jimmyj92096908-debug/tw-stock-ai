import unittest
from datetime import date,timedelta
import numpy as np
from scripts import v111_daily_breakout_coverage as g

CAL=[(date(2024,1,1)+timedelta(days=i)).isoformat() for i in range(240)]

def lookup(prices):
    return {d:{"date":d,"open":str(int(o)),"high":str(int(h)),"low":str(int(l)),
        "close":str(int(c)),"volume":1000,"assumed_fillable":True}
        for d,(o,h,l,c) in zip(CAL,prices) if o>0}

def original(prices,i):
    z=lookup(prices);days=CAL[i-g.W+1:i+1]
    if len(days)!=g.W or any(d not in z for d in days):return "MISSING_HISTORY"
    return "FRESH" if g.f.pilot.wave.analyze([z[d] for d in days])["status"]=="BREAKOUT_CANDIDATE" else "NO_FRESH_BREAKOUT"

class DailyCoverage(unittest.TestCase):
    def test_exact_fresh_breakout_and_future_prefix(self):
        a=np.tile([100,102,99,100],(240,1))
        a[150,2]=80;a[158,1]=120;a[166,2]=95
        a[179]=[100,122,99,121]
        self.assertEqual(original(a,179),"FRESH")
        self.assertEqual(g.FastWave(a).status(179),"FRESH")
        self.assertEqual(g.FastWave(a[:180]).status(179),"FRESH")
        a[180:]=[200,201,199,200]
        self.assertEqual(g.FastWave(a).status(179),"FRESH")
        self.assertEqual(g.FastWave(a).status(178),"MISSING_HISTORY")
        a[20]=0
        self.assertEqual(g.FastWave(a).status(179),"MISSING_HISTORY")

    def test_random_prefix_and_rolling_boundary_parity(self):
        rng=np.random.default_rng(111)
        for seed in range(4):
            z=rng.integers(80,150,240)
            a=np.column_stack((z,z+rng.integers(1,15,240),z-rng.integers(1,15,240),z))
            if seed==1:a[25]=0
            fast=g.FastWave(a)
            for i in range(179,240):
                self.assertEqual(fast.status(i),original(a,i),(seed,i))

    def test_breakout_invalidation_and_prior_break(self):
        a=np.tile([100,102,99,100],(240,1))
        a[150,2]=80;a[158,1]=120;a[166,2]=95;a[179]=[100,122,99,121]
        for idx,bar in ((177,[100,102,94,100]),(173,[100,122,99,121])):
            z=a.copy();z[idx]=bar
            self.assertEqual(g.FastWave(z).status(179),original(z,179))
            self.assertNotEqual(g.FastWave(z).status(179),"FRESH")

    def test_sparse_window_compatible_schema(self):
        from collections import Counter
        rows=[{"stock_id":"1001","score":.1,"screen":"BREAKOUT","status":"OPEN_REJECTED",
               "net":dict.fromkeys(g.f.ARMS,0.)}]
        found={(179,"twse","1001"):rows[0],(179,"twse","1002"):{"stock_id":"1002","screen":"NO_FRESH_BREAKOUT"}}
        old={"date":CAL[179],**g.f.window_report([("1001",.1,0.),("1002",.2,0.)],found,179,"twse")}
        self.assertEqual(g.window(179,"twse",CAL,Counter({"BREAKOUT":1,"NO_FRESH_BREAKOUT":1}),rows),old)

    def test_incremental_only_changes_and_common_outcomes(self):
        def row(s,score,value):
            return {"stock_id":s,"score":score,"screen":"BREAKOUT",
                "status":"ASSUMED_ENTRY_COMPLETE" if value is not None else "UNKNOWN_PATH",
                "net":dict.fromkeys(g.f.ARMS,value)}
        from collections import Counter
        windows=[]
        for i,rows in ((179,[row("1001",1,.3),row("1002",0,.1)]),
                       (180,[row("1001",1,.3)]),
                       (181,[row("1001",1,.3),row("1002",0,None)])):
            windows.append(g.window(i,"twse",CAL,Counter({"BREAKOUT":len(rows)}),rows))
        z=g.incremental(windows)
        self.assertEqual(z["ranking_changes_selection_windows"],2)
        self.assertEqual(z["common_complete_windows"],1)
        self.assertAlmostEqual(z["ranked_minus_all"]["hold20"]["mean"],.1)
        self.assertTrue(z["all_includes_ranked"])

if __name__=="__main__":unittest.main()
