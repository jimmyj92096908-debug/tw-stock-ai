from fractions import Fraction
import unittest
from scripts.v64_validation_action_review import CASH, assess, select_events


class ActionReview(unittest.TestCase):
    def setUp(self):
        self.row = {"market": "twse", "stock_id": "2330", "signal_date": "2025-01-02",
                    "horizon": 5, "entry_date": "2025-01-03", "exit_date": "2025-01-09",
                    "raw_price_return_diagnostic": "0.1", "training_eligible": False,
                    "total_return": None, "return_label": None,
                    "gap_categories": ["FULL_DAY_NEWS_HALT"], "reasons": []}
        self.entry = (1000000, 1000000, 1000000, 1000000, 1000)
        self.exit = (1100000, 1100000, 1100000, 1100000, 1000)
        self.cash = ("twse", "2330", "2025-01-06", CASH)

    def check(self, events, witnesses=None, row=None):
        return assess(self.row if row is None else row, events,
                      witnesses or {}, self.entry, self.exit)

    def test_no_event_is_not_coverage(self):
        result = self.check([])
        self.assertEqual(result["status"], "NO_OBSERVED_EVENT_COVERAGE_UNVERIFIED")
        self.assertFalse(result["corporate_action_coverage_verified"])
        self.assertIsNone(result["total_return"])

    def test_strict_cash_scenario(self):
        result = self.check([self.cash], {self.cash: Fraction(2)})
        self.assertEqual(result["status"], "STRICT_CASH_ARITHMETIC_SCENARIO_ONLY")
        self.assertEqual(result["cash_scenario"]["return_fraction"], "3/25")
        self.assertFalse(result["training_eligible"])
        self.assertFalse(result["cash_entitlement_verified"])

    def test_entry_day_blocked(self):
        e = ("twse", "2330", "2025-01-03", CASH)
        result = self.check([e], {e: Fraction(2)})
        self.assertIn("ENTRY_DAY_ENTITLEMENT_UNVERIFIED", result["blocking_reasons"])
        self.assertIsNone(result["cash_scenario"])

    def test_exit_day_included(self):
        e = ("twse", "2330", "2025-01-09", CASH)
        self.assertEqual(select_events([self.row], {e}), [[e]])

    def test_nonreference_date_included(self):
        e = ("twse", "2330", "2025-01-05", CASH)
        self.assertEqual(select_events([self.row], {e}), [[e]])

    def test_outside_and_other_issuer_excluded(self):
        events = {self.cash, ("twse", "2330", "2025-01-02", CASH),
                  ("tpex", "2330", "2025-01-06", CASH),
                  ("twse", "2317", "2025-01-06", CASH),
                  ("twse", "2330", "2025-01-10", CASH)}
        self.assertEqual(select_events([self.row], events), [[self.cash]])

    def test_cash_without_witness(self):
        self.assertIn("CASH_WITNESS_UNAVAILABLE",
                      self.check([self.cash])["blocking_reasons"])

    def test_non_cash_blocked(self):
        e = ("twse", "2330", "2025-01-06", "CAPITAL_REDUCTION")
        self.assertIn("NONCASH_OR_MIXED_EVENT", self.check([e])["blocking_reasons"])

    def test_action_halt_not_overridden_by_cash(self):
        row = {**self.row, "gap_categories": ["CORPORATE_ACTION_HALT"]}
        result = self.check([self.cash], {self.cash: Fraction(2)}, row)
        self.assertIsNone(result["cash_scenario"])
        self.assertIn("CORPORATE_ACTION_HALT_ECONOMICS_UNRESOLVED", result["blocking_reasons"])

    def test_unresolved_cause_blocks_cash(self):
        row = {**self.row, "reasons": ["GAP_CAUSE_UNRESOLVED"]}
        self.assertIsNone(self.check([self.cash], {self.cash: Fraction(2)}, row)["cash_scenario"])

    def test_duplicate_rejected(self):
        with self.assertRaisesRegex(ValueError, "EVENT_SCOPE"):
            self.check([self.cash, self.cash])

    def test_raw_return_parity(self):
        with self.assertRaisesRegex(ValueError, "RAW_RETURN_PARITY"):
            self.check([], row={**self.row, "raw_price_return_diagnostic": "0.2"})

    def test_upstream_approval_rejected(self):
        with self.assertRaisesRegex(ValueError, "UPSTREAM_APPROVAL"):
            self.check([], row={**self.row, "training_eligible": True})


if __name__ == "__main__":
    unittest.main()
