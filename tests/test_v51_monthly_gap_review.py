import hashlib
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from scripts.v51_monthly_gap_review import review,parse_monthly

def payload(close="103"):
    return {"stat":"OK","title":"114年01月 2330 台積電 各日成交資訊",
            "fields":["日期","成交股數","開盤價","最高價","最低價","收盤價"],
            "data":[["114/01/03","1000","100","105","98",close],["114/01/06","0","--","--","--","--"]]}
def save(folder,name,obj,receipt=True):
    raw=json.dumps(obj,ensure_ascii=False).encode()
    (folder/(name+".json")).write_bytes(raw)
    if receipt:
        (folder/(name+"-receipt.json")).write_text(json.dumps({"raw_sha256":hashlib.sha256(raw).hexdigest()}))
class MonthlyGapReview(unittest.TestCase):
    def test_content_receipt_and_missing_prices(self):
        with TemporaryDirectory() as root:
            folder=Path(root)/"official-stock-day-cache"
            folder.mkdir()
            save(folder,"arbitrary-name",payload())
            r=review({("twse","2025-01-03"):{"2330"},("twse","2025-01-06"):{"2330"},
                      ("twse","2025-01-07"):{"2330"},("twse","2025-02-03"):{"2330"},
                      ("tpex","2025-01-03"):{"3105"}},root)
            self.assertEqual(r["twse_gap_outcomes"],{"valid_candidate":1,"conflicting_candidate":0,
                "unpriced_or_invalid_row":1,"no_row_in_matched_month":1,"no_matched_month":1})
            self.assertEqual(r["tpex_gap_keys_not_examined_by_monthly_parser"],1)
            self.assertEqual(r["approved_new_rows"],0)
    def test_conflict_and_unreceipted_payload(self):
        with TemporaryDirectory() as root:
            folder=Path(root)/"official-stock-day-cache"
            folder.mkdir()
            save(folder,"a",payload())
            save(folder,"b",payload("104"),receipt=False)
            gaps={("twse","2025-01-03"):{"2330"}}
            self.assertEqual(review(gaps,root)["twse_gap_outcomes"]["valid_candidate"],1)
            save(folder,"b",payload("104"))
            self.assertEqual(review(gaps,root)["twse_gap_outcomes"]["conflicting_candidate"],1)
    def test_duplicate_date_and_ambiguous_title(self):
        obj=payload()
        obj["data"].append(obj["data"][0])
        with self.assertRaises(ValueError):
            parse_monthly(obj)
        obj=payload()
        obj["title"]+=" 2317"
        with self.assertRaises(ValueError):
            parse_monthly(obj)
