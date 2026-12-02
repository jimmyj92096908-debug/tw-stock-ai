import unittest
import numpy as np
from scripts.v77_protective_allocation_research import allocate,sequence,validate_group
from scripts.v76_protective_path_research import examine,ARMS,SLIPS
from scripts.v68_partial_position_research import position_stats
from scripts.v70_net_win_classification import empty_stats
from scripts.v51_adaptive_ridge_research import net

def stats(values,slip=10):
    return position_stats(values,np.arange(len(values)),slip) if len(values) else empty_stats()

class ProtectiveAllocation(unittest.TestCase):
    def test_empty(self):
        r=allocate(empty_stats(),.75)
        self.assertEqual(r["cash_fraction"],1)
        self.assertEqual(r["complete_net_return"],0)
    def test_cash(self):
        r=allocate(stats([np.nan,.2]),0)
        self.assertEqual(r["complete_net_return"],0)
        self.assertEqual(r["missing_weight"],0)
    def test_cap(self):
        r=allocate(stats([.1,.2]),.75)
        self.assertAlmostEqual(r["invested_fraction"],.1)
        self.assertAlmostEqual(r["position_weight"],.05)
    def test_full_budget(self):
        r=allocate(stats([.1]*100),.5)
        self.assertAlmostEqual(r["invested_fraction"],.5)
        self.assertAlmostEqual(r["known_contribution"],.5*net(.1,10))
    def test_missing_preserved(self):
        r=allocate(stats([.1,np.nan]),.5)
        self.assertIsNone(r["complete_net_return"])
        self.assertAlmostEqual(r["missing_weight"],.05)
        self.assertAlmostEqual(r["all_unknown_total_loss_scenario"],.05*net(.1,10)-.05)
    def test_all_missing(self):
        r=allocate(stats([np.nan]*20),.75)
        self.assertAlmostEqual(r["all_unknown_total_loss_scenario"],-.75)
    def test_invalid_budget(self):
        with self.assertRaisesRegex(ValueError,"BUDGET"):
            allocate(stats([.1]),1.)
    def test_compounding(self):
        a=allocate(stats([.1]*20),.5)
        b=allocate(stats([-.1]*20),.5)
        r=sequence([a,b])
        x,y=a["complete_net_return"],b["complete_net_return"]
        self.assertAlmostEqual(r["compounded_net_if_all_complete"],(1+x)*(1+y)-1)
        self.assertAlmostEqual(r["stress_path_window_boundary_drawdown"],-y)
    def test_incomplete_sequence(self):
        a=allocate(stats([np.nan]*20),.25)
        r=sequence([a])
        self.assertIsNone(r["compounded_net_if_all_complete"])
        self.assertAlmostEqual(r["stress_path_window_boundary_drawdown"],.25)
    def group(self):
        dates=list("12345")
        bars={("twse","2330",d):(100,111,94,101,100) for d in dates}
        g=examine([(("twse","2330"),.01),(("twse","2317"),np.nan)],bars,{},dates)
        old={"positions":{str(s):stats([.01,np.nan],s) for s in SLIPS}}
        return g,old
    def test_matched_group(self):
        g,o=self.group()
        validate_group(g,o,5)
    def test_bad_denominator(self):
        g,o=self.group()
        o["positions"]["10"]=stats([.01])
        with self.assertRaisesRegex(ValueError,"MATCHED_DENOMINATOR"):
            validate_group(g,o,5)
    def test_bad_holding(self):
        g,o=self.group()
        g["arms"]["expiry"]["holding_sessions_sum"]=4
        with self.assertRaisesRegex(ValueError,"EXPIRY"):
            validate_group(g,o,5)

if __name__=="__main__":
    unittest.main()
