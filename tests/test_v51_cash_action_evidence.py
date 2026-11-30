import unittest
import hashlib
import json
from decimal import Decimal
from pathlib import Path
from tempfile import TemporaryDirectory
from scripts.v51_cash_action_evidence import collect,reconcile,period,number

DAYS=["2025-01-02","2025-01-03","2025-01-06"]
ID=("tpex","3105",DAYS[1],"CASH_DIVIDEND_CANDIDATE")

class CashEvidence(unittest.TestCase):
    def test_strict_witness_and_mismatch(self):
        def reader(cb):
            cb(("tpex","3105",DAYS[0],"1000000,1000000,1000000,1000000,1000"))
            cb(("tpex","3105",DAYS[1],"980000,980000,980000,980000,1000"))
            return {"rows_sha256":"test"}
        values=tuple(map(Decimal,("2","100","98","0","0")))
        r=reconcile({ID:{values}},DAYS,reader)
        self.assertEqual(r["markets"]["tpex"]["strict_cash_arithmetic_witness"],1)
        bad=tuple(map(Decimal,("2","101","99","0","0")))
        self.assertEqual(reconcile({ID:{bad}},DAYS,reader)["markets"]["tpex"]["prior_close_differs"],1)
        self.assertEqual(reconcile({ID:{values,bad}},DAYS,reader)["markets"]["tpex"]["amount_conflict"],1)
        missing=values[:3]+(None,Decimal(0))
        self.assertEqual(reconcile({ID:{missing}},DAYS,reader)["markets"]["tpex"]["bonus_or_subscription_not_explicit_zero"],1)
    def test_duplicate_receipts_and_outside_period(self):
        with TemporaryDirectory() as root:
            f=Path(root)/"official-tpex-action-cache"
            f.mkdir()
            obj={"stat":"OK","fields":["代號","除權息日期","權/息","現金股利","除權息前收盤價","除權息參考價","每仟股無償配股","現金增資股數"],
                 "data":[["3105","114/01/03","息","2","100","98","0","0"],["3105","114/02/03","息","3","100","97","0","0"]]}
            raw=json.dumps(obj,ensure_ascii=False).encode()
            (f/"raw.json").write_bytes(raw)
            receipt={"response_sha256":hashlib.sha256(raw).hexdigest(),"source":"https://www.tpex.org.tw/www/zh-tw/bulletin/exDailyQ","kind":"ex","start":"2025-01-01","end":"2025-01-31"}
            for n in ("a","b"):
                (f/(n+".json")).write_text(json.dumps(receipt))
            candidates,r=collect(root)
            self.assertEqual(set(candidates),{ID})
            self.assertEqual(r["receipt_diagnostics"]["tpex"]["hash_and_source_matched_receipts"],2)
            self.assertEqual(r["receipt_diagnostics"]["tpex"]["four_digit_outside_requested_rows"],2)
    def test_period_and_numbers(self):
        self.assertIsNone(number("--"))
        self.assertIsNone(number("NaN"))
        self.assertIsNone(number("1,2"))
        self.assertEqual(number("1,000.25"),Decimal("1000.25"))
        with self.assertRaises(ValueError):
            period({"start":"2023-01-01","end":"2025-01-01"})
