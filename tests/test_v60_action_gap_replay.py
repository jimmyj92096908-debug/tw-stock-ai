import unittest
from scripts import v60_action_gap_replay as a

class ActionGapReplay(unittest.TestCase):
    def test_inclusive_interval(self):
        j={"stock_id":"2832","dates":["2025-10-22","2025-10-31","2025-11-03"]}
        r=a.classify(j,{d:{"status":"NO_ROW"} for d in j["dates"]})
        self.assertEqual([x["status"] for x in r],["NOTICE_INTERVAL_AND_MONTHLY_ABSENCE_MATCH"]*2+["REVIEW_REQUIRED"])
        self.assertTrue(all(not x["approved_price_repair"] for x in r))

    def test_no_false_halt(self):
        j={"stock_id":"2327","dates":["2025-08-14"]}
        self.assertEqual(a.classify(j,{"2025-08-14":{"status":"UNVERIFIED_NO_DATA_OR_ERROR"}})[0]["status"],"REVIEW_REQUIRED")
        with self.assertRaisesRegex(ValueError,"ACTION_OUTCOME_SCOPE"):
            a.classify(j,{})

    def test_receipt_mismatch(self):
        j={"stock_id":"2327","month":"2025-08","dates":["2025-08-14"]}
        with self.assertRaisesRegex(ValueError,"ACTION_RECEIPT"):
            a.verify_capture(j,b"{}",{"captured_at_utc":"2026-12-01T18:00:00+00:00"},{})

    def test_scope(self):
        self.assertEqual(set(a.ORDER),set(a.NOTICES))
        self.assertEqual(sum(a.COUNTS),51)
        self.assertEqual(a.NOTICES["2327"][2],"par_value_change")
