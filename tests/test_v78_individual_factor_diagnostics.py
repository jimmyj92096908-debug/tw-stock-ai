import unittest
import numpy as np
from scripts.v78_individual_factor_diagnostics import (
    NAMES,BINS,SLIPS,quantiles,distribution,correlations,window,summarize)
from scripts.v51_integrated_ridge_research import cross_rank

def fixture():
    v=np.arange(20,dtype=float)
    x=np.column_stack([v,-v,np.zeros(20)]+[v]*12)
    return np.column_stack([cross_rank(x),v/100,v/200])

class IndividualFactorDiagnostics(unittest.TestCase):
    def test_factor_contract(self):
        self.assertEqual(len(NAMES),15)
        self.assertEqual(len(set(NAMES)),15)
        self.assertEqual(len(BINS),5)
    def test_continuous_quantiles(self):
        v=cross_rank(np.arange(20).reshape(-1,1))[:,0]
        self.assertEqual([len(i) for i in quantiles(v)],[4]*5)
    def test_constant_quantiles(self):
        self.assertEqual([len(i) for i in quantiles(np.zeros(20))],[0,0,20,0,0])
    def test_tie_preservation(self):
        v=cross_rank(np.repeat([0.,1.],[17,3]).reshape(-1,1))[:,0]
        groups=quantiles(v)
        self.assertEqual(sorted(len(i) for i in groups),[0,0,0,3,17])
    def test_invalid_rank(self):
        for v in (np.zeros(9),np.full(20,np.nan),np.ones(20)):
            with self.assertRaisesRegex(ValueError,"RANK_INPUT"):
                quantiles(v)
    def test_icir(self):
        r=distribution([.1,.2,.3])
        self.assertAlmostEqual(r["mean"],.2)
        self.assertAlmostEqual(r["icir_unannualized"],2)
    def test_undefined_icir(self):
        for v in ([],[.2],[.2,.2]):
            self.assertIsNone(distribution(v)["icir_unannualized"])
    def test_correlation(self):
        c,ok=correlations(fixture()[:,:15])
        self.assertAlmostEqual(c[0,1],-1)
        self.assertAlmostEqual(c[0,3],1)
        self.assertFalse(ok[0,2])
        self.assertFalse(ok[2,2])
    def test_rank_ic(self):
        r=window(fixture(),5)["factors"]
        self.assertAlmostEqual(r[NAMES[0]]["rank_ic"],1)
        self.assertAlmostEqual(r[NAMES[1]]["rank_ic"],-1)
        self.assertIsNone(r[NAMES[2]]["rank_ic"])
    def test_missing_not_reranked(self):
        a=fixture()
        a[-1,15]=np.nan
        r=window(a,5)["factors"][NAMES[0]]["bins"]["Q5"]["10"]
        self.assertEqual((r["selected"],r["known"],r["missing"]),(4,3,1))
    def test_all_missing(self):
        a=fixture()
        a[:,15]=np.nan
        r=summarize([window(a,5)])["factors"][NAMES[0]]
        self.assertEqual(r["rank_ic"]["valid_windows"],0)
        self.assertIsNone(r["bins"]["Q5"]["10"]["known_only_mean_net"])
        self.assertEqual(r["bins"]["Q5"]["10"]["missing"],4)
    def test_spread_and_conservation(self):
        r=summarize([window(fixture(),5),window(fixture(),5)])
        for f in r["factors"].values():
            for slip in SLIPS:
                self.assertEqual(sum(f["bins"][b][str(slip)]["selected"] for b in BINS),40)
        a=r["factors"][NAMES[0]]
        self.assertGreater(a["paired_window_spread"]["10"]["mean_known_only_Q5_minus_Q1"],0)
        self.assertEqual(a["paired_window_spread"]["10"]["matched_windows"],2)
        self.assertIsNone(r["factors"][NAMES[2]]["paired_window_spread"]["10"]["mean_known_only_Q5_minus_Q1"])
        self.assertEqual(r["equal_window_factor_rank_correlations"][0][2]["windows"],0)

if __name__=="__main__":
    unittest.main()
