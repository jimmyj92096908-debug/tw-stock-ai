import hashlib
import json
from pathlib import Path
import tempfile
import unittest

from scripts.v63_validation_endpoint_evidence import (
    compare, coverage, observation, safe_pair, scaled_ohlc,
)


class EndpointEvidence(unittest.TestCase):
    def setUp(self):
        self.bar = (1000000, 1200000, 900000, 1100000, 1000)
        self.prices = self.bar[:4]

    def test_exact_ohlcv(self):
        self.assertEqual(compare(self.bar, self.prices, 1000, shares=True), "OHLCV_MATCH")

    def test_lots_not_shares(self):
        self.assertEqual(compare(self.bar, self.prices, 1, shares=False),
                         "OHLC_MATCH_VOLUME_UNIT_UNVERIFIED")

    def test_volume_mismatch(self):
        self.assertEqual(compare(self.bar, self.prices, 2, shares=True),
                         "OHLC_MATCH_VOLUME_MISMATCH")

    def test_price_mismatch(self):
        self.assertEqual(compare(self.bar, (1, 2, 1, 2), 1000, shares=True), "OHLC_MISMATCH")

    def test_zero_volume(self):
        self.assertEqual(compare(self.bar, self.prices, 0, shares=True), "NO_VALID_PRICE_CANDIDATE")

    def test_price_scale(self):
        self.assertEqual(scaled_ohlc(["100", "120", "90", "110"]), self.prices)
        self.assertIsNone(scaled_ohlc(["100.00001", "120", "90", "110"]))
        self.assertIsNone(scaled_ohlc(["100", "90", "110", "110"]))
        self.assertIsNone(scaled_ohlc(["--", "120", "90", "110"]))

    def test_missing_archive_distinct_from_missing_row(self):
        self.assertEqual(observation(None, self.bar), {"status": "ARCHIVE_UNAVAILABLE"})
        self.assertEqual(observation((None, {"body_sha256": "a"}), self.bar),
                         {"status": "NO_ROW", "body_sha256": "a"})

    def test_cache_hash(self):
        with tempfile.TemporaryDirectory() as folder:
            p = Path(folder)
            day = "2025-01-02"
            body = p / (day + ".response.json")
            proof = p / (day + ".receipt.json")
            self.assertIsNone(safe_pair(p, day))
            body.write_bytes(b"{}")
            with self.assertRaisesRegex(ValueError, "CACHE_PAIR_INCOMPLETE"):
                safe_pair(p, day)
            proof.write_text(json.dumps({"raw_sha256": hashlib.sha256(b"{}").hexdigest()}))
            self.assertEqual(safe_pair(p, day)[0], b"{}")
            body.write_bytes(b'{"changed":true}')
            with self.assertRaisesRegex(ValueError, "CACHE_HASH"):
                safe_pair(p, day)

    def test_conflicting_receipt_hash(self):
        with tempfile.TemporaryDirectory() as folder:
            p = Path(folder)
            day = "2025-01-02"
            (p / (day + ".response.json")).write_bytes(b"{}")
            (p / (day + ".receipt.json")).write_text(json.dumps({
                "raw_sha256": hashlib.sha256(b"{}").hexdigest(), "sha256": "bad"}))
            with self.assertRaisesRegex(ValueError, "CACHE_HASH"):
                safe_pair(p, day)

    def test_coverage_all_six_types_not_only_known_halts(self):
        row = {"market": "twse", "stock_id": "2330", "entry_date": "2025-01-03",
               "exit_date": "2025-01-09", "signal_date": "2025-01-02", "horizon": 5,
               "raw_price_return_diagnostic": "0.1"}
        result = coverage([row])
        self.assertEqual(len(result), 6)
        self.assertTrue(all(not r["coverage_verified"] and len(r["windows"]) == 1 for r in result))

    def test_coverage_blocked_endpoint_not_queued(self):
        self.assertEqual(coverage([{"raw_price_return_diagnostic": None}]), [])

    def test_coverage_retains_distinct_horizons(self):
        row = {"market": "twse", "stock_id": "2330", "entry_date": "2025-01-03",
               "exit_date": "2025-01-09", "signal_date": "2025-01-02", "horizon": 5,
               "raw_price_return_diagnostic": "0.1"}
        result = coverage([row, {**row, "horizon": 20, "exit_date": "2025-02-07"}])
        self.assertEqual(len(result), 6)
        self.assertTrue(all(len(r["windows"]) == 2 for r in result))


if __name__ == "__main__":
    unittest.main()
