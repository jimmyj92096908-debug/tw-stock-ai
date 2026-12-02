import unittest
import numpy as np
from scripts.v68_partial_position_research import position_stats,aggregate,parity
from scripts.v51_adaptive_ridge_research import net

class PartialPositions(unittest.TestCase):
    def test_partial_keeps_original_selection(self):
        a=position_stats([.1,float("nan"),.9,-.1],[0,1,3],10)
        self.assertEqual((a["selected"],a["known"],a["missing"],a["wins"],a["losses"]),(3,2,1,1,1))
        self.assertAlmostEqual(a["net_sum"],float(net(np.array([.1,-.1]),10).sum()))
    def test_unselected_missing_does_not_block(self):
        a=position_stats([.1,float("nan")],[0],10)
        self.assertEqual(a["known"],1)
    def test_no_known(self):
        a=aggregate([position_stats([float("nan")],[0],10)])
        self.assertIsNone(a["known_only_net_win_fraction"])
        self.assertEqual(a["all_selected_net_win_fraction_lower"],0)
        self.assertEqual(a["all_selected_net_win_fraction_upper"],1)
    def test_bounds(self):
        a=aggregate([position_stats([.1,float("nan"),-.1],[0,1,2],10)])
        self.assertAlmostEqual(a["known_fraction"],2/3)
        self.assertAlmostEqual(a["all_selected_net_win_fraction_lower"],1/3)
        self.assertAlmostEqual(a["all_selected_net_win_fraction_upper"],2/3)
        self.assertEqual(a["known_only_net_win_fraction"],.5)
    def test_slippage(self):
        self.assertGreater(position_stats([.1],[0],0)["net_sum"],position_stats([.1],[0],50)["net_sum"])
    def test_bad_indices(self):
        for idx in ([0,0],[-1],[1],[0.0],[]):
            with self.assertRaisesRegex(ValueError,"POSITION_INPUT"):
                position_stats([.1],idx,10)
    def test_invalid_returns(self):
        for y in ([-1],[float("inf")],[-2]):
            with self.assertRaisesRegex(ValueError,"POSITION_INPUT"):
                position_stats(y,[0],10)
    def test_invalid_slip(self):
        with self.assertRaisesRegex(ValueError,"POSITION_INPUT"):
            position_stats([.1],[0],1)
    def test_empty_aggregate(self):
        with self.assertRaisesRegex(ValueError,"EMPTY_RECORDS"):
            aggregate([])
    def test_bad_conservation(self):
        a=position_stats([.1],[0],10)
        a["wins"]=2
        with self.assertRaisesRegex(ValueError,"CONSERVATION"):
            aggregate([a])
    def test_parent_parity(self):
        row={"signal_date":"2025-01-02","exit_date":"2025-01-09","cohort_rows":50,
             "selected_rows":10,"missing_labels":1,"selected_missing_labels":0,
             "max_inverse_atr_sleeve_weight":.1,"results":{}}
        parity(row,row)
        with self.assertRaisesRegex(ValueError,"V60_WINDOW_PARITY"):
            parity(row,{**row,"selected_missing_labels":1})
    def test_complete_parent_parity(self):
        row={"signal_date":"2025-01-02","exit_date":"2025-01-09","cohort_rows":50,
             "selected_rows":10,"missing_labels":0,"selected_missing_labels":0,
             "max_inverse_atr_sleeve_weight":.1,"results":{"10":{
             "selected_trades":10,"selected_positive":4,"benchmark":.01,
             "selected_gain_sum":.2,"selected_loss_abs_sum":.1,"policies":{"cash":0.0}}}}
        parity(row,row)
        changed={**row,"results":{"10":{**row["results"]["10"],"selected_positive":5}}}
        with self.assertRaisesRegex(ValueError,"V60_WIN_PARITY"):
            parity(row,changed)

if __name__=="__main__":
    unittest.main()
