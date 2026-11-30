import unittest
from scripts.v51_issuer_depth import summarize_depth
class IssuerDepth(unittest.TestCase):
    def test_slot_conservation_and_gaps(self):
        dates=["2025-01-02","2025-01-03","2025-01-06","2025-01-07"]
        rows=[("twse","2330",dates[1]),("twse","2330",dates[3])]
        r=summarize_depth(rows,dates,{"twse":{"2330","2317"},"tpex":set()})
        x=r["markets"]["twse"]
        self.assertEqual(x["internal_unobserved_slots"],1)
        self.assertEqual(x["before_first_observed_slots"],1)
        self.assertEqual(x["unclassified_slots_for_issuers_without_observations"],4)
        self.assertEqual(x["issuers_observed_on_last_reference_day"],1)
        self.assertEqual(r["status"],"ISSUER_DEPTH_REVIEW_REQUIRED")
    def test_contiguous_not_same_as_depth(self):
        from datetime import date,timedelta
        dates=[(date(2025,1,1)+timedelta(days=x)).isoformat() for x in range(121)]
        rows=[("twse","2330",d) for i,d in enumerate(dates) if i!=60]
        r=summarize_depth(rows,dates,{"twse":{"2330"},"tpex":set()})["markets"]["twse"]
        self.assertEqual(r["at_least_observed_sessions"]["120"],1)
        self.assertEqual(r["at_least_consecutive_sessions_anywhere"]["120"],0)
        self.assertEqual(r["at_least_consecutive_sessions_ending_reference_last_day"]["60"],1)
    def test_duplicate_and_outside_reference(self):
        dates=["2025-01-02"]
        roster={"twse":{"2330"},"tpex":set()}
        with self.assertRaises(ValueError):
            summarize_depth([("twse","2330",dates[0])]*2,dates,roster)
        r=summarize_depth([("twse","2330","2025-01-01")],dates,roster)
        self.assertEqual(r["markets"]["twse"]["rows_outside_reference"],1)
        self.assertEqual(r["approved_training_rows"],0)
