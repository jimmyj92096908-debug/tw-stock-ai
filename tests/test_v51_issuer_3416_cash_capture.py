import hashlib
import datetime as dt
import json
from unittest.mock import patch, MagicMock
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from scripts.v51_issuer_3416_cash_capture import HEADER, EXPECTED, inspect, replay, make_receipt, verify_receipt, verify_directory, capture, URL

def fixture(*rows):
    return ("<table>" + "".join("<tr>" + "".join("<td>"+s+"</td>" for s in r) + "</tr>" for r in rows) + "</table>").encode("utf-8")

class IssuerCapture(unittest.TestCase):
    def test_exact_candidate_no_approval(self):
        raw = fixture(HEADER, EXPECTED)
        r = inspect(raw)
        self.assertEqual(r["cash_ntd_per_share"], "5")
        self.assertEqual(r["raw_sha256"], hashlib.sha256(raw).hexdigest())
        self.assertEqual(r["new_cash_witnesses"], 0)
        self.assertEqual(r["approved_training_rows"], 0)
        self.assertEqual(r["model_release"], "BLOCKED")

    def test_conflict_duplicate_and_drift(self):
        changed = list(EXPECTED)
        changed[1] = "5.01"
        for raw in (fixture(HEADER, changed), fixture(HEADER, EXPECTED, EXPECTED), fixture(EXPECTED), fixture(HEADER, EXPECTED)*2):
            with self.subTest(raw=raw), self.assertRaises(ValueError):
                inspect(raw)

    def test_date_and_type_drift(self):
        for index, value in ((2, "1"), (5, "2023/7/3"), (6, "2023/7/20")):
            changed = list(EXPECTED)
            changed[index] = value
            with self.assertRaises(ValueError):
                inspect(fixture(HEADER, changed))

    def test_optional_html_end_tags(self):
        raw = ("<table><thead><tr>" + "".join("<th>"+v for v in HEADER)
               + "<tbody><tr>" + "".join("<td>"+v for v in EXPECTED)
               + "</table>").encode("utf-8")
        self.assertEqual(inspect(raw)["cash_ntd_per_share"], "5")

    def test_optional_tags_preserve_duplicate_and_truncation_guards(self):
        raw = ("<table><tr>" + "".join("<th>"+v for v in HEADER)
               + ("<tr>" + "".join("<td>"+v for v in EXPECTED))*2
               + "</table>").encode("utf-8")
        with self.assertRaises(ValueError):
            inspect(raw)
        with self.assertRaises(ValueError):
            inspect(fixture(HEADER, EXPECTED).replace(b"</table>", b""))

    def test_replay_no_network_no_write_no_observation_claim(self):
        with TemporaryDirectory() as d:
            source = Path(d) / "source.html"
            raw = fixture(HEADER, EXPECTED)
            source.write_bytes(raw)
            r = replay(source)
            self.assertEqual(r["http_requests"], 0)
            self.assertIsNone(r["observed_at_utc"])
            self.assertFalse(r["original_retrieval_receipt_verified"])
            self.assertEqual(source.read_bytes(), raw)
            self.assertEqual(list(Path(d).iterdir()), [source])

    def test_receipt_checks_and_no_approval(self):
        raw = fixture(HEADER, EXPECTED)
        stamp = dt.datetime.now(dt.timezone.utc).isoformat()
        receipt = make_receipt(raw, stamp)
        report = verify_receipt(raw, receipt)
        self.assertTrue(report["receipt_content_consistency_verified"])
        self.assertFalse(report["receipt_independently_authenticated"])
        self.assertFalse(report["historical_publication_time_verified"])
        self.assertEqual(report["approved_training_rows"], 0)
        for key, value in (("raw_sha256", "0"*64), ("raw_size_bytes", 0),
                           ("source_url", "https://example.com"),
                           ("observed_at_utc", "2099-01-01T00:00:00+00:00"),
                           ("observed_at_utc", "2023-06-30T00:00:00")):
            with self.subTest(key=key), self.assertRaises(ValueError):
                verify_receipt(raw, {**receipt, key: value})
        with self.assertRaises(ValueError):
            verify_receipt(raw+b" ", receipt)

    def test_capture_preserves_receipt_before_failed_parse(self):
        raw = b"<html>bad table</html>"
        response = MagicMock()
        response.__enter__.return_value = response
        response.status = 200
        response.geturl.return_value = URL
        response.headers.get_content_type.return_value = "text/html"
        response.read.return_value = raw
        with TemporaryDirectory() as d:
            out = Path(d) / "new"
            with patch("scripts.v51_issuer_3416_cash_capture.urllib.request.build_opener") as opener:
                opener.return_value.open.return_value = response
                with self.assertRaises(ValueError):
                    capture(out)
                self.assertEqual(opener.return_value.open.call_count, 1)
                with self.assertRaises(FileExistsError):
                    capture(out)
            self.assertEqual((out/"source.html").read_bytes(), raw)
            self.assertEqual(json.loads((out/"receipt.json").read_text(encoding="utf-8"))["raw_sha256"], hashlib.sha256(raw).hexdigest())
            self.assertFalse((out/"candidate.json").exists())

    def test_directory_verification_is_offline(self):
        raw = fixture(HEADER, EXPECTED)
        with TemporaryDirectory() as d:
            out = Path(d)
            (out/"source.html").write_bytes(raw)
            (out/"receipt.json").write_text(json.dumps(make_receipt(raw, dt.datetime.now(dt.timezone.utc).isoformat())), encoding="utf-8")
            with patch("scripts.v51_issuer_3416_cash_capture.urllib.request.build_opener", side_effect=AssertionError("unexpected network")):
                report = verify_directory(out)
            self.assertEqual(report["http_requests"], 0)
            self.assertEqual(len(list(out.iterdir())), 2)
            self.assertEqual(report["affected_5d_paths_previously_reported"], 4)
            self.assertFalse(report["prior_event_binding_recomputed"])

if __name__ == "__main__":
    unittest.main()
