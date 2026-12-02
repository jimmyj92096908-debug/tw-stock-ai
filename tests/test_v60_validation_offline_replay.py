import json
from pathlib import Path
import tempfile
import unittest

from scripts import v60_validation_offline_replay as replay


class OfflineValidationReplayTests(unittest.TestCase):
    def test_source_change_fails_before_parsing(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / "source.json").write_bytes(b"{}")
            with self.assertRaisesRegex(ValueError, "SOURCE_HASH"):
                replay.pinned(root, "source.json", replay.digest(b"[]"))

    def test_missing_row_does_not_establish_halt(self):
        self.assertEqual(replay.classify({"status": "NO_ROW"}, None), ("NO_MONTHLY_ROW", {}))

    def test_volume_and_transactions_are_independent_of_valid_ohlc(self):
        for volume in ("0", "2"):
            with self.subTest(volume=volume):
                category, evidence = replay.classify({
                    "status": "UNPRICED_OR_ZERO_VOLUME",
                    "raw_row": ["114/07/03", volume, "1", "--", "--", "--", "--", "--", "1,001"],
                }, None)
                self.assertEqual(category, "NO_VALID_REGULAR_LOT_BAR")
                self.assertEqual(evidence["reported_volume"], int(volume))
                self.assertEqual(evidence["reported_trade_count"], 1001)
                self.assertEqual(evidence["raw_ohlc"], ["--"] * 4)

    def test_resume_is_excluded_and_both_ends_require_session_anchors(self):
        sessions = {"2025-02-05", "2025-02-06", "2025-02-07"}
        interval = {"start_inclusive": "2025-02-05", "resume_exclusive": "2025-02-07",
                    "kind": "CAPITAL_REDUCTION"}
        self.assertEqual(replay.notice_category(interval, "2025-02-06", sessions), "CORPORATE_ACTION_HALT")
        with self.assertRaisesRegex(ValueError, "NOTICE_INTERVAL"):
            replay.notice_category(interval, "2025-02-07", sessions)
        with self.assertRaisesRegex(ValueError, "NOTICE_INTERVAL"):
            replay.notice_category({**interval, "resume_exclusive": "2025-02-08"}, "2025-02-06", sessions)

    def test_announcement_anchor_requires_matching_issuer_and_resume_date(self):
        doc = {"stat": "OK", "data": [[1, "1234", "name", "114/02/05", "8:00", "114/02/06", "8:00"]]}
        sources = {"twse-2025-trading-halts.json": json.dumps(doc).encode()}
        interval = {"start_inclusive": "2025-02-05", "resume_exclusive": "2025-02-06",
                    "kind": "FULL_DAY_NEWS_HALT"}
        replay.verify_notice(sources, interval, "twse", "1234")
        with self.assertRaisesRegex(ValueError, "NEWS_HALT_ANCHOR"):
            replay.verify_notice(sources, interval, "twse", "2345")
        with self.assertRaisesRegex(ValueError, "NEWS_HALT_ANCHOR"):
            replay.verify_notice(sources, {**interval, "resume_exclusive": "2025-02-07"}, "twse", "1234")

    def test_retrospective_notice_does_not_change_features_or_execute_missing_edges(self):
        sessions = ["2025-02-03", "2025-02-04", "2025-02-05", "2025-02-06"]
        cases = [("1234", sessions[1:]), ("2345", sessions[2:3])]
        records = [
            {"market": "twse", "stock_id": stock, "signal_date": sessions[0],
             "exit_date": sessions[-1], "defects": [{"date": day} for day in days]}
            for stock, days in cases
        ]
        parent = {"results": [{"horizon": 5, "records": records},
                              {"horizon": 20, "records": records}]}
        gaps = {("twse", stock, day): {"date": day} for stock, days in cases for day in days}
        baseline = replay.diagnostic_policy(parent, gaps, sessions)
        later = {key: {**row, "category": "CORPORATE_ACTION_HALT",
                       "notice_point_in_time_verified": False} for key, row in gaps.items()}
        self.assertEqual(replay.diagnostic_policy(parent, later, sessions), baseline)
        self.assertEqual([(r["horizon"], r["stock_id"]) for r in baseline],
                         [(5, "1234"), (5, "2345"), (20, "1234"), (20, "2345")])
        for row in baseline:
            blocked = row["stock_id"] == "1234"
            self.assertEqual((row["entry_blocked"], row["exit_blocked"]), (blocked, blocked))
            self.assertEqual((row["entry_date"], row["exit_date"]), (sessions[1], sessions[-1]))
            self.assertIsNone(row["score_time_halt_feature"])
            self.assertIsNone(row["return_label"])
            self.assertFalse(row["training_eligible"])

    def test_daily_archive_is_separate_and_requires_exact_dates(self):
        day = "2025-07-03"
        table = {"date": "114/07/03", "title": replay.DAILY_TITLE,
                 "category": replay.DAILY_CATEGORY, "totalCount": 1,
                 "fields": replay.DAILY_FIELDS,
                 "data": [["2729", "----", "----", "----", "----", "0", "0"]]}
        doc = {"stat": "ok", "date": "20250703", "tables": [table]}
        raw = json.dumps(doc).encode()
        with self.assertRaisesRegex(ValueError, "TPEx_DAILY_IDENTITY"):
            replay.daily_table(raw, "2025-07-07")
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            self.assertIsNone(replay.daily_evidence(root, day))
            receipt = {"date": day, "source": replay.TPEX_DAILY_URL,
                       "params": {"date": "2025/07/03", "type": "EW", "response": "json"},
                       "response_sha256": replay.digest(raw)}
            (root / (day + ".receipt.json")).write_text(json.dumps(receipt), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "TPEx_DAILY_PAIR_INCOMPLETE"):
                replay.daily_evidence(root, day)
            (root / (day + ".response.json")).write_bytes(raw)
            source = replay.daily_evidence(root, day)
            actual = replay.daily_observation(source, "2729")
            self.assertEqual(actual["status"], "DAILY_ZERO_TOTALS_NO_OHLC")
            self.assertEqual(actual["body_sha256"], replay.digest(raw))
            self.assertEqual(replay.daily_observation(source, "5287")["status"], "DAILY_NO_ROW")
