from copy import deepcopy
import unittest

import numpy as np

from scripts import v60_execution_policy_audit as policy


CALENDAR = [f"2025-01-{d:02d}" for d in range(2, 16)] + ["2026-01-02"]
SIGNAL, ENTRY, EXIT = CALENDAR[0], CALENDAR[1], CALENDAR[5]


def defect(market="twse", stock="1234", gaps=(ENTRY, EXIT)):
    return {"market": market, "stock_id": stock, "signal_date": SIGNAL, "horizon": 5,
            "entry_date": ENTRY, "exit_date": EXIT, "path_gap_dates": list(gaps),
            "entry_blocked": ENTRY in gaps, "exit_blocked": EXIT in gaps,
            "return_label": None, "score_time_halt_feature": None}


class ExecutionPolicyTests(unittest.TestCase):
    def test_future_gaps_do_not_change_projected_state(self):
        self.assertEqual(policy.projected_state(ENTRY, EXIT, {ENTRY, EXIT}, SIGNAL), "ENTRY_PENDING")
        self.assertEqual(policy.projected_state(ENTRY, EXIT, {EXIT}, ENTRY), "EXIT_PENDING")
        self.assertEqual(policy.projected_state(ENTRY, EXIT, {EXIT}, EXIT),
                         "UNSETTLED_EXIT_UNUSABLE_BAR")
        self.assertEqual(policy.projected_state(ENTRY, EXIT, {ENTRY, EXIT}, EXIT),
                         "SKIP_ENTRY_UNUSABLE_BAR")

    def test_interior_missing_and_observed_endpoints_are_distinct(self):
        self.assertEqual(policy.projected_state(ENTRY, EXIT, {CALENDAR[2]}, EXIT),
                         "HOLDING_PATH_INCOMPLETE")
        self.assertEqual(policy.projected_state(ENTRY, EXIT, set(), EXIT),
                         "PATH_AVAILABLE_FILL_UNVERIFIED")

    def test_retains_market_identity_and_ignores_later_evidence(self):
        twse, tpex = defect(), defect("tpex", gaps=(EXIT,))
        payload = {"affected_validation_windows": [twse, tpex]}
        original = policy.index_affected(payload, CALENDAR)
        tpex["retrospective_notice"] = "HALT"
        tpex["retrospective_odd_lot_fill"] = "29.20"
        self.assertEqual(original, policy.index_affected(payload, CALENDAR))
        rows = original[5, SIGNAL]
        self.assertEqual({(r["market"], r["stock_id"], r["gap_kind"]) for r in rows},
                         {("twse", "1234", "ENTRY_AND_EXIT_GAP"), ("tpex", "1234", "EXIT_GAP")})
        self.assertTrue(all(r["return_label"] is None and r["settled_proceeds"] is None
                            and not r["fill_verified"] for r in rows))
        payload["affected_validation_windows"].append(deepcopy(twse))
        with self.assertRaisesRegex(ValueError, "POLICY_AFFECTED_KEY"):
            policy.index_affected(payload, CALENDAR)

    def test_report_keeps_denominator_when_a_label_is_missing(self):
        second = CALENDAR[6]
        records = [
            {"signal_date": SIGNAL, "exit_date": EXIT, "cohort_rows": 10, "selected_rows": 2,
             "missing_labels": 1, "selected_missing_labels": 1, "results": {}},
            {"signal_date": second, "exit_date": CALENDAR[11], "cohort_rows": 15, "selected_rows": 3,
             "missing_labels": 0, "selected_missing_labels": 0, "results": {"old_result": 1.25}},
        ]
        summary = {"scheduled_windows": 2, "complete_windows": 1, "missing_windows": 1,
                   "missing_labels": 1, "full_scheduled_coverage": False,
                   "selected_validation_policy": None}
        calibration = [{"last_training_exit": "2024-12-31", "calibration_windows": 2,
                        "calibration_labeled_rows": 24, "calibration_missing_labels": 1,
                        "calibration_first_signal": SIGNAL, "calibration_last_exit": CALENDAR[11]}]
        affected = {(5, SIGNAL): [defect()]}
        result = policy.audit_period(records, summary, calibration, dict(affected), CALENDAR,
                                     5, "2025", "calibration")
        self.assertEqual(result["cohort_rows_retained"], 25)
        self.assertEqual(result["baseline_observed_outcome_rows"], 24)
        self.assertEqual(result["baseline_missing_outcome_rows"], 1)
        self.assertTrue(all(w["portfolio_return"] is None and w["benchmark_return"] is None
                            for w in result["windows"]))
        records[0]["cohort_rows"] = 9
        with self.assertRaisesRegex(ValueError, "POLICY_WINDOW_CONSERVATION"):
            policy.audit_period(records, summary, calibration, dict(affected), CALENDAR,
                                5, "2025", "calibration")

    def test_schedule_rejects_horizon_maturing_outside_period(self):
        record = {"signal_date": CALENDAR[-6], "exit_date": CALENDAR[-1]}
        with self.assertRaisesRegex(ValueError, "POLICY_WINDOW_SEQUENCE"):
            policy.audit_period([record], {}, [], {}, CALENDAR, 5, "2025", "calibration")

    def test_keyed_membership_rejects_same_day_feature_and_duplicates(self):
        window = {"signal_date": ENTRY}
        report = {"outputs": [{"horizon": 5, "validation": {"windows": [window]},
                              "diagnostic": {"windows": []}}]}
        check = policy.KeyedCohortAudit(report, CALENDAR)
        features = np.zeros(15)
        with self.assertRaisesRegex(ValueError, "POLICY_POINT_IN_TIME_KEY"):
            check.receive("twse", "1234", ENTRY, ENTRY, features, (float("nan"), 0.0))
        check.receive("twse", "1234", ENTRY, SIGNAL, features, (float("nan"), 0.0))
        self.assertEqual(check.missing[5, ENTRY], {("twse", "1234")})
        self.assertEqual(check.day_rows[1], 1)
        with self.assertRaisesRegex(ValueError, "POLICY_POINT_IN_TIME_KEY"):
            check.receive("twse", "1234", ENTRY, SIGNAL, features, (0.0, 0.0))
