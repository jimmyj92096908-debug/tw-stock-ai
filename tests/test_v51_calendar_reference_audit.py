import hashlib
import json
import unittest
from datetime import date
from pathlib import Path
from tempfile import TemporaryDirectory
from scripts.v51_calendar_reference_audit import parse_month,audit
from tests.test_v51_history_batch_audit import write,row

def payload(days):
    raw=json.dumps({"stat":"OK","fields":["日期","成交金額"],"data":[[d,"100"] for d in days]}).encode()
    return raw,{"sha256":hashlib.sha256(raw).hexdigest()}

class CalendarReference(unittest.TestCase):
    def test_roc_and_gregorian(self):
        raw,receipt=payload(["114/01/03","2025/01/06"])
        self.assertEqual(parse_month(raw,receipt,"2025-01"),{date(2025,1,3),date(2025,1,6)})
    def test_invalid_receipt_wrong_month_and_duplicate(self):
        raw,receipt=payload(["114/01/03"])
        with self.assertRaises(ValueError):
            parse_month(raw,{"sha256":"0"*64},"2025-01")
        with self.assertRaises(ValueError):
            parse_month(raw,receipt,"2025-02")
        raw,receipt=payload(["114/01/03","2025/01/03"])
        with self.assertRaises(ValueError):
            parse_month(raw,receipt,"2025-01")
    def test_local_date_comparison_never_approves_calendar(self):
        with TemporaryDirectory() as root:
            p=Path(root)/"official-market-calendar-cache"
            p.mkdir()
            raw,receipt=payload(["114/01/03","114/01/06"])
            (p/"twse-fmtqik-2025-01.response.json").write_bytes(raw)
            (p/"twse-fmtqik-2025-01.receipt.json").write_text(json.dumps(receipt))
            write(root,1,[row()],selected={"twse":["2330"],"tpex":[]})
            r=audit(root,1)
            self.assertEqual(r["reference_months_parsed"],1)
            self.assertEqual(r["markets"]["twse"]["reference_dates_without_observed_bar"],["2025-01-06"])
            self.assertFalse(r["historical_calendar_coverage_verified"])
            self.assertEqual(r["approved_training_rows"],0)
