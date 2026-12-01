import hashlib
import json
import tempfile
import unittest
from pathlib import Path
from scripts.v51_next_session_technical import replay_saved,eligible_markets,error_code,resume_records

class TechnicalResume(unittest.TestCase):
    def test_saved_receipt_and_tamper(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            raw=b'{"stat":"ok"}'
            rec={"source":"https://example.invalid","params":{"date":"2026/11/27"},
                 "raw_sha256":hashlib.sha256(raw).hexdigest(),"size":len(raw),
                 "captured_at_utc":"2026-12-01T03:20:31+00:00"}
            record={**rec,"market":"tpex","kind":"quote"}
            (root/"tpex-quote.receipt.json").write_text(json.dumps(rec),encoding="utf8")
            p=root/"tpex-quote.response.json"
            p.write_bytes(raw)
            self.assertEqual(replay_saved(root,record,rec["source"],rec["params"])[0],raw)
            p.write_bytes(b'{"stat":"no"}')
            with self.assertRaisesRegex(ValueError,"RESUME_BYTES"):
                replay_saved(root,record,rec["source"],rec["params"])
    def test_market_isolation(self):
        rows=[{"market":"tpex","kind":k,"status":"PARSED_DATED_QUOTE" if k=="quote" else "PARSED_OBSERVED_EVENTS"} for k in ("quote","ex","reduction")]
        rows += [{"market":"twse","kind":"quote","status":"PARSED_DATED_QUOTE"}]
        self.assertEqual(eligible_markets(rows),["tpex"])
        self.assertEqual(eligible_markets(rows[:-2]),[])
    def test_safe_error(self):
        self.assertEqual(error_code(ValueError("HTTP_STATUS")),"HTTP_STATUS")
        self.assertEqual(error_code(ValueError("private value")),"ValueError")
    def test_prior_failure_guard(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)/"report.json"
            p.write_text("{}",encoding="utf8")
            (Path(tmp)/"report").mkdir()
            with self.assertRaisesRegex(ValueError,"RESUME_REPORT"):
                resume_records(p)
