import hashlib
import unittest
from scripts.v51_issuer_3416_cash_capture import HEADER, EXPECTED, inspect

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

if __name__ == "__main__":
    unittest.main()
