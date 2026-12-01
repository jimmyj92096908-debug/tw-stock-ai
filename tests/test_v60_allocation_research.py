import unittest
import numpy as np
from scripts import v60_allocation_research as a

class AllocationResearch(unittest.TestCase):
    def test_cap_and_normalization(self):
        x=np.r_[.0001,np.ones(19)]
        w=a.sleeve(x,"inverse_atr")
        self.assertAlmostEqual(w[0],.1)
        self.assertAlmostEqual(w.sum(),1.)
        self.assertTrue((w<=.1+1e-12).all())
        np.testing.assert_allclose(a.sleeve(np.ones(20),"equal"),.05)
        with self.assertRaisesRegex(ValueError,"ALLOC_INPUT"):
            a.sleeve(np.ones(9),"equal")

    def test_cash_cost_and_missing(self):
        y=np.array([.1,-.1]);w=np.array([.5,.5])
        self.assertEqual(a.portfolio_return(y,w,0.,10),0.)
        v=a.portfolio_return(y,w,1.,10)
        self.assertLess(v,0.)
        self.assertAlmostEqual(a.portfolio_return(y,w,.5,10),v/2)
        self.assertLess(a.portfolio_return(y,w,1.,50),v)
        self.assertIsNone(a.portfolio_return([.1,np.nan],w,1.,10))

    def rows(self,value):
        return [{"results":{"10":{"policies":{k:value*exp for k,(_,exp) in a.POLICIES.items()}}}} for _ in range(5)]

    def test_select_cash_or_invest(self):
        self.assertEqual(a.select(self.rows(-.1))[0],"cash")
        self.assertEqual(a.select(self.rows(.1))[0],"equal_100")
        self.assertEqual(a.select(self.rows(0.))[0],"cash")
        self.assertIsNone(a.select(self.rows(.1)+[{"results":{}}]*6)[0])

    def test_missing_full_cohort(self):
        x=np.zeros((100,17));x[:,15]=.05
        p=np.arange(100,dtype=float);atr=np.full(100,.02)
        calendar=["d"+str(i) for i in range(6)]
        r=a.window(x,atr,p,5,0,calendar)
        self.assertEqual(r["selected_rows"],20)
        self.assertEqual(r["results"]["10"]["selected_positive"],20)
        x[0,15]=np.nan
        r=a.window(x,atr,p,5,0,calendar)
        self.assertEqual(r["selected_missing_labels"],0)
        self.assertEqual(r["missing_labels"],1)
        self.assertEqual(r["results"],{})

    def test_report_win_semantics(self):
        x=np.zeros((100,17));x[:,15]=.05
        r=a.window(x,np.full(100,.02),np.arange(100,dtype=float),5,0,["d"+str(i) for i in range(6)])
        s=a.report([r],"equal_100")["slippage_bps_per_side"]["10"]
        self.assertEqual(s["selected_position_net_win_fraction"],1.)
        self.assertIsNone(s["policies"]["cash"]["win_rate"])
        self.assertEqual(s["policies"]["equal_100"]["win_rate"],1.)
        self.assertIsNone(s["selected_unweighted_profit_factor"])
