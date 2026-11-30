import unittest
from tests.test_v51_raw_label_readiness import DAYS
from tests.test_v51_technical_research import row
from scripts.v51_action_path_overlap import Overlap

class OverlapTest(unittest.TestCase):
    def test_entry_after_entry_and_full_history(self):
        events=[("twse","2330",DAYS[i],"CASH") for i in (1,250,251)]
        a=Overlap(DAYS,events)
        for d in DAYS:
            a.price(row(d))
        for i in (249,250,251):
            a.feature(["twse","2330",DAYS[i],[]])
        r=a.report({"twse":3})
        self.assertEqual(r["complete_path_action_overlap"]["twse"]["5"]["entry_and_after_entry"],1)
        self.assertEqual(r["complete_path_action_overlap"]["twse"]["5"]["entry_only"],1)
        self.assertEqual(r["complete_path_action_overlap"]["twse"]["5"]["no_observed_candidate"],1)
        self.assertEqual(r["feature_history_overlap"]["twse"]["candidate_in_contiguous_history"],3)
        self.assertEqual(r["feature_history_overlap"]["twse"]["candidate_in_last_240_sessions"],2)
    def test_censor_and_gap_not_complete(self):
        a=Overlap(DAYS,[("twse","2330",DAYS[245],"RIGHTS")])
        for i,d in enumerate(DAYS):
            if i!=245:
                a.price(row(d))
        a.feature(["twse","2330",DAYS[240],[]])
        r=a.report({"twse":1})
        self.assertEqual(r["markets"]["twse"]["5"]["missing_future_session"],1)
        self.assertEqual(sum(r["complete_path_action_overlap"]["twse"]["5"].values()),0)
        self.assertEqual(r["candidate_events_without_observed_bar"],1)
    def test_no_event_is_not_coverage_and_censored(self):
        a=Overlap(DAYS,[])
        for d in DAYS:
            a.price(row(d))
        a.feature(["twse","2330",DAYS[-1],[]])
        r=a.report({"twse":1})
        self.assertEqual(r["markets"]["twse"]["20"]["right_censored"],1)
        self.assertEqual(sum(r["complete_path_action_overlap"]["twse"]["20"].values()),0)
