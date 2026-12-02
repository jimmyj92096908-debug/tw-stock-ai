import json
import unittest
from scripts.v65_validation_reduction_economics import focus, raw_evidence

class ReductionEvidence(unittest.TestCase):
    def setUp(self):
        self.label = {"market":"twse","stock_id":"2330","signal_date":"2025-01-02",
                      "horizon":5,"entry_date":"2025-01-03","exit_date":"2025-01-09",
                      "training_eligible":False,"total_return":None,"observed_events":[]}
        self.gap = {"market":"twse","stock_id":"2330","date":"2025-01-06",
                    "category":"CORPORATE_ACTION_HALT",
                    "notice_interval":{"kind":"CAPITAL_REDUCTION"},
                    "notice_sha256s":{"source.json":"abc"}}
        self.event = ("twse","2330","2025-01-09","CAPITAL_REDUCTION")

    def test_halt_selected(self):
        row, = focus([self.label],[self.gap])
        self.assertEqual(row["halt_dates"],["2025-01-06"])
        self.assertFalse(row["share_cash_terms_verified"])

    def test_non_action_gap_excluded(self):
        self.assertEqual(focus([self.label],[{**self.gap,"category":"FULL_DAY_NEWS_HALT"}]),[])

    def test_outside_path_excluded(self):
        self.assertEqual(focus([self.label],[{**self.gap,"date":"2025-01-10"}]),[])

    def test_other_market_excluded(self):
        self.assertEqual(focus([self.label],[{**self.gap,"market":"tpex"}]),[])

    def test_observed_event_without_halt_included(self):
        row, = focus([{**self.label,"observed_events":[list(self.event)]}],[])
        self.assertEqual(row["halt_dates"],[])
        self.assertIsNone(row["approved_total_return"])

    def test_notice_required(self):
        with self.assertRaisesRegex(ValueError,"MISSING_INTERVAL"):
            focus([self.label],[{**self.gap,"notice_interval":None}])

    def test_duplicate_path_rejected(self):
        with self.assertRaisesRegex(ValueError,"DUPLICATE_PATH"):
            focus([self.label,self.label],[self.gap])

    def test_no_upstream_approval(self):
        with self.assertRaisesRegex(ValueError,"APPROVAL"):
            focus([{**self.label,"training_eligible":True}],[self.gap])

    def test_raw_exact_fields_retained(self):
        raw = {"cash":"--","ratio":"1,000"}
        row, = raw_evidence({self.event:{json.dumps(raw)}},{self.event})
        self.assertEqual(row["raw_table_rows"],[raw])
        self.assertFalse(row["economic_terms_verified"])

    def test_conflicting_variants_preserved(self):
        row, = raw_evidence({self.event:{'{"x":1}','{"x":2}'}},{self.event})
        self.assertEqual(row["raw_row_count"],2)
        self.assertFalse(row["economic_terms_verified"])

    def test_missing_not_zero(self):
        row, = raw_evidence({}, {self.event})
        self.assertEqual(row["status"],"NO_STRICT_RAW_ROW")
        self.assertFalse(row["economic_terms_verified"])

if __name__=="__main__":
    unittest.main()
