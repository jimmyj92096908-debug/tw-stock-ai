import hashlib
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from scripts.v51_issuer_3416_cash_capture import HEADER, EXPECTED, inspect, replay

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

if __name__ == "__main__":
    unittest.main()
