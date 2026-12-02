import copy
from datetime import date, timedelta
import json
import unittest

from scripts import v60_validation_offline_replay as v60
from scripts.v61_validation_label_eligibility import inventory


class Eligibility(unittest.TestCase):
    def setUp(self):
        self.calendar = [(date(2025, 1, 1) + timedelta(days=i)).isoformat()
                         for i in range(21)]
        signal, entry, middle, exit_day = (self.calendar[i] for i in (0, 1, 3, 5))
        self.label = {
            "horizon": 5, "market": "twse", "stock_id": "2330", "signal_date": signal,
            "entry_date": entry, "exit_date": exit_day, "entry_blocked": False,
            "exit_blocked": False, "return_label": None, "training_eligible": False,
            "score_time_halt_feature": None, "path_gap_dates": [middle],
        }
        self.gap = {
            "market": "twse", "stock_id": "2330", "date": middle,
            "category": "CORPORATE_ACTION_HALT", "entry_or_exit_key": False,
            "affected_labels": [[5, "twse", "2330", signal]],
            "notice_point_in_time_verified": False, "regular_lot_execution_verified": False,
            "cause_unresolved": False,
        }
        self.replay = {
            "status": "V60_VALIDATION_OFFLINE_REPLAY_COMPLETE",
            "label_rebuild": "BLOCKED", "model_release": "BLOCKED",
            "approved_new_rows": 0, "approved_training_rows": 0,
            "trade_authorized": False,
            "calendar_sha256": v60.digest(json.dumps(
                self.calendar, separators=(",", ":")).encode()),
            "gaps": [self.gap], "affected_validation_windows": [self.label],
        }

    def run_inventory(self):
        return inventory(self.replay, self.calendar)

    def test_interior_corporate_action_blocked(self):
        row, = self.run_inventory()
        self.assertEqual(row["disposition"], "INTERIOR_REVIEW_BLOCKED")
        self.assertIn("CORPORATE_ACTION_TOTAL_RETURN_UNVERIFIED", row["reasons"])
        self.assertIsNone(row["return_label"])
        self.assertFalse(row["training_eligible"])
        self.assertIsNone(row["score_time_halt_feature"])

    def test_entry_blocked_without_date_shift(self):
        self.gap["date"] = self.label["entry_date"]
        self.gap["entry_or_exit_key"] = True
        self.label.update(entry_blocked=True, path_gap_dates=[self.gap["date"]])
        row, = self.run_inventory()
        self.assertEqual(row["disposition"], "ENDPOINT_BLOCKED")
        self.assertEqual(row["entry_date"], self.calendar[1])
        self.assertIn("ENTRY_BAR_UNAVAILABLE", row["reasons"])

    def test_exit_blocked_without_date_shift(self):
        self.gap["date"] = self.label["exit_date"]
        self.gap["entry_or_exit_key"] = True
        self.label.update(exit_blocked=True, path_gap_dates=[self.gap["date"]])
        row, = self.run_inventory()
        self.assertEqual(row["exit_date"], self.calendar[5])
        self.assertIn("EXIT_BAR_UNAVAILABLE", row["reasons"])

    def test_unresolved_cause(self):
        self.gap.update(category="NO_VALID_REGULAR_LOT_BAR", cause_unresolved=True)
        row, = self.run_inventory()
        self.assertIn("GAP_CAUSE_UNRESOLVED", row["reasons"])

    def test_no_mutation(self):
        before = copy.deepcopy(self.replay)
        self.run_inventory()
        self.assertEqual(self.replay, before)

    def test_reject_calendar_hash(self):
        self.replay["calendar_sha256"] = "bad"
        with self.assertRaisesRegex(ValueError, "CALENDAR_HASH"):
            self.run_inventory()

    def test_reject_shifted_horizon(self):
        self.label["exit_date"] = self.calendar[6]
        with self.assertRaisesRegex(ValueError, "LABEL_SCOPE"):
            self.run_inventory()

    def test_reject_misclassified_endpoint(self):
        self.label["entry_blocked"] = True
        with self.assertRaisesRegex(ValueError, "ENDPOINT_PARITY"):
            self.run_inventory()

    def test_reject_future_halt_feature(self):
        self.label["score_time_halt_feature"] = True
        with self.assertRaisesRegex(ValueError, "LABEL_SCOPE"):
            self.run_inventory()

    def test_reject_fabricated_price_return(self):
        self.label["return_label"] = 0.0
        with self.assertRaisesRegex(ValueError, "LABEL_SCOPE"):
            self.run_inventory()

    def test_reject_missing_reverse_reference(self):
        self.gap["affected_labels"] = []
        with self.assertRaisesRegex(ValueError, "REVERSE_REFERENCE_PARITY"):
            self.run_inventory()

    def test_reject_duplicate_gap(self):
        self.replay["gaps"].append(copy.deepcopy(self.gap))
        with self.assertRaisesRegex(ValueError, "GAP_SCOPE"):
            self.run_inventory()

    def test_reject_duplicate_label(self):
        self.replay["affected_validation_windows"].append(copy.deepcopy(self.label))
        with self.assertRaisesRegex(ValueError, "LABEL_SCOPE"):
            self.run_inventory()

    def test_reject_approval(self):
        self.replay["approved_training_rows"] = 1
        with self.assertRaisesRegex(ValueError, "UPSTREAM_GATE"):
            self.run_inventory()

    def test_reject_excluded_security(self):
        self.gap["stock_id"] = "1589"
        with self.assertRaisesRegex(ValueError, "GAP_SCOPE"):
            self.run_inventory()


if __name__ == "__main__":
    unittest.main()
