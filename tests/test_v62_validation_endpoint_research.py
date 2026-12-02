import copy
from decimal import Decimal
import unittest

from scripts.v62_validation_endpoint_research import (
    path_keys, reconstruct, valid_bar,
)


class EndpointResearch(unittest.TestCase):
    def setUp(self):
        self.calendar = ["2025-01-02", "2025-01-03", "2025-01-06",
                         "2025-01-07", "2025-01-08", "2025-01-09"]
        self.index = {d: i for i, d in enumerate(self.calendar)}
        self.label = {
            "market": "twse", "stock_id": "2330", "horizon": 5,
            "signal_date": self.calendar[0], "entry_date": self.calendar[1],
            "exit_date": self.calendar[5], "path_gap_dates": [self.calendar[3]],
            "entry_blocked": False, "exit_blocked": False,
            "disposition": "INTERIOR_REVIEW_BLOCKED", "return_label": None,
            "training_eligible": False, "score_time_halt_feature": None,
            "gap_categories": ["CORPORATE_ACTION_HALT"],
        }
        self.keys = path_keys(self.label, self.calendar, self.index)
        self.bars = {k: (100, 120, 90, 110, 1000) for k in self.keys}
        del self.bars[self.keys[2]]
        self.bars[self.keys[-1]] = (110, 130, 100, 125, 1000)

    def test_exact_raw_price_ratio_not_total_return(self):
        r = reconstruct(self.label, self.keys, self.bars)
        self.assertEqual(Decimal(r["raw_price_return_diagnostic"]), Decimal("0.25"))
        self.assertIsNone(r["return_label"])
        self.assertIsNone(r["total_return"])
        self.assertFalse(r["training_eligible"])
        self.assertFalse(r["actual_execution_verified"])
        self.assertFalse(r["feature_point_in_time_verified"])

    def test_entry_missing_blocks(self):
        del self.bars[self.keys[0]]
        self.label.update(entry_blocked=True, disposition="ENDPOINT_BLOCKED",
                          path_gap_dates=[self.calendar[1], self.calendar[3]])
        r = reconstruct(self.label, self.keys, self.bars)
        self.assertIsNone(r["raw_price_return_diagnostic"])
        self.assertEqual(r["entry_date"], self.calendar[1])

    def test_exit_missing_blocks(self):
        del self.bars[self.keys[-1]]
        self.label.update(exit_blocked=True, disposition="ENDPOINT_BLOCKED",
                          path_gap_dates=[self.calendar[3], self.calendar[5]])
        r = reconstruct(self.label, self.keys, self.bars)
        self.assertIsNone(r["raw_price_return_diagnostic"])
        self.assertEqual(r["exit_date"], self.calendar[5])

    def test_zero_volume_not_executable(self):
        self.assertFalse(valid_bar((100, 120, 90, 110, 0)))

    def test_invalid_ohlc_rejected(self):
        with self.assertRaisesRegex(ValueError, "SNAPSHOT_BAR"):
            valid_bar((100, 90, 110, 110, 100))

    def test_noninteger_rejected(self):
        with self.assertRaisesRegex(ValueError, "SNAPSHOT_BAR"):
            valid_bar((100.0, 120, 90, 110, 100))

    def test_missing_gap_drift_rejected(self):
        self.bars[self.keys[2]] = (100, 120, 90, 110, 100)
        with self.assertRaisesRegex(ValueError, "SNAPSHOT_DEFECT_PARITY"):
            reconstruct(self.label, self.keys, self.bars)

    def test_endpoint_flag_drift_rejected(self):
        self.label["entry_blocked"] = True
        with self.assertRaisesRegex(ValueError, "ENDPOINT_PARITY"):
            reconstruct(self.label, self.keys, self.bars)

    def test_disposition_drift_rejected(self):
        self.label["disposition"] = "ENDPOINT_BLOCKED"
        with self.assertRaisesRegex(ValueError, "DISPOSITION_PARITY"):
            reconstruct(self.label, self.keys, self.bars)

    def test_shifted_date_rejected(self):
        self.label["entry_date"] = self.calendar[2]
        with self.assertRaisesRegex(ValueError, "PATH_HORIZON"):
            path_keys(self.label, self.calendar, self.index)

    def test_approval_rejected(self):
        self.label["training_eligible"] = True
        with self.assertRaisesRegex(ValueError, "UPSTREAM_APPROVAL"):
            reconstruct(self.label, self.keys, self.bars)

    def test_no_mutation(self):
        before = copy.deepcopy((self.label, self.bars))
        reconstruct(self.label, self.keys, self.bars)
        self.assertEqual((self.label, self.bars), before)


if __name__ == "__main__":
    unittest.main()
