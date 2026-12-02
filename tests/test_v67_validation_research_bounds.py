import unittest
from scripts.v67_validation_research_bounds import bounds, scenario_impact
from scripts.v60_allocation_research import POLICIES

def complete(n=10,wins=4):
    return {"cohort_rows":50,"selected_rows":n,"missing_labels":0,"selected_missing_labels":0,
            "results":{"10":{"selected_trades":n,"selected_positive":wins,
                       "policies":{k:exposure*.1 for k,(_,exposure) in POLICIES.items()}}}}

def missing(n=10,sel=1):
    return {"cohort_rows":50,"selected_rows":n,"missing_labels":2,"selected_missing_labels":sel,
            "results":{}}

class ValidationBounds(unittest.TestCase):
    def test_complete_bounds(self):
        r=bounds([complete()])
        self.assertEqual(r["selected_net_win_fraction_lower"],.4)
        self.assertEqual(r["selected_net_win_fraction_upper"],.4)
    def test_unknown_window_positions_not_only_missing(self):
        r=bounds([complete(),missing()])
        self.assertEqual(r["selected_positions_with_missing_raw_label"],1)
        self.assertEqual(r["selected_positions_with_unreported_outcomes"],10)
        self.assertEqual(r["selected_net_win_fraction_lower"],.2)
        self.assertEqual(r["selected_net_win_fraction_upper"],.7)
    def test_no_selected_missing_still_unreported(self):
        r=bounds([missing(sel=0)])
        self.assertEqual(r["selected_net_win_fraction_upper"],1)
        self.assertEqual(r["selected_net_win_fraction_lower"],0)
    def test_loss_stress(self):
        r=bounds([complete(),missing()])["long_only_missing_window_total_loss_stress"]
        self.assertEqual(r["cash"],0)
        self.assertEqual(r["equal_100"],-1)
        self.assertAlmostEqual(r["equal_50"],-.475)
    def test_bad_counts(self):
        with self.assertRaisesRegex(ValueError,"WINDOW_COUNTS"):
            bounds([missing(sel=3)])
    def test_missing_with_results(self):
        with self.assertRaisesRegex(ValueError,"INCOMPLETE_HAS_RESULTS"):
            bounds([{**complete(),"missing_labels":1}])
    def test_complete_without_results(self):
        with self.assertRaisesRegex(ValueError,"COMPLETE_MISSING_RESULTS"):
            bounds([{**missing(sel=0),"missing_labels":0}])
    def test_bad_wins(self):
        with self.assertRaisesRegex(ValueError,"OUTCOME_COUNTS"):
            bounds([complete(wins=11)])
    def test_invalid_cash(self):
        a=complete()
        a["results"]["10"]["policies"]["cash"]=.01
        with self.assertRaisesRegex(ValueError,"POLICY_RETURN"):
            bounds([a])
    def test_nonfinite_return(self):
        a=complete()
        a["results"]["10"]["policies"]["equal_100"]=float("nan")
        with self.assertRaisesRegex(ValueError,"POLICY_RETURN"):
            bounds([a])
    def test_empty(self):
        with self.assertRaisesRegex(ValueError,"EMPTY_WINDOWS"):
            bounds([])
    def test_approval_block(self):
        r={"status":"V66_ACTION_ECONOMIC_SCENARIOS_COMPLETE","reviewed_paths":7,
           "scenario_count":7,"reference_parity_count":4,
           "approved_training_rows":1,"approved_total_return_rows":0}
        with self.assertRaisesRegex(ValueError,"V66_REPORT"):
            scenario_impact([],r)

if __name__=="__main__":
    unittest.main()
