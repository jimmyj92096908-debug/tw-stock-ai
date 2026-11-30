import csv
import io
import unittest
from scripts.v51_mops_annual_cash_import import FIELDS, review, parse_day, amount

def raw(*rows,encoding="utf-8-sig",header=FIELDS):
    s=io.StringIO()
    w=csv.writer(s)
    w.writerow(header)
    w.writerows(rows)
    return s.getvalue().encode(encoding)

class AnnualCash(unittest.TestCase):
    def test_exact_decimal_and_roster(self):
        x=review(raw(("3416","融程電","112/06/30","4.76385498","0"),
                     ("3045","台灣大","2023/06/30","4.3","0"),("1589","排除","112/06/30","5","0")))
        self.assertEqual(x["candidate_count"],2)
        self.assertEqual(len(x["unresolved"]),22)
        self.assertEqual(x["candidates"][1]["cash_ntd_per_share"],"4.76385498")
        self.assertFalse(x["candidates"][1]["exact_exchange_match"])
        self.assertEqual(x["approved_training_rows"],0)
    def test_blank_not_zero(self):
        x=review(raw(("3045","台灣大","112/06/30","4.3","-")))
        self.assertEqual(x["candidate_count"],0)
    def test_duplicate_not_revision(self):
        r=("3045","台灣大","112/06/30","4.3","0")
        x=review(raw(r,r))
        self.assertEqual(x["candidate_count"],0)
        self.assertIn("multiple event rows",next(t["reason"] for t in x["unresolved"] if t["stock_id"]=="3045"))
    def test_wrong_day_and_bad_date(self):
        x=review(raw(("3045","台灣大","112/06/29","4.3","0"),
                     ("3416","融程電","112/06/31","5","0")))
        self.assertEqual(x["candidate_count"],0)
    def test_encoding_and_bad_header(self):
        x=review(raw(("3045","台灣大","112/06/30","4.3","0"),encoding="cp950"),"cp950")
        self.assertEqual(x["candidate_count"],1)
        with self.assertRaises(ValueError):
            review(raw(header=("公司代號","現金股利")))
        with self.assertRaises(ValueError):
            review(raw(header=FIELDS+(FIELDS[0],)))
    def test_no_missing_or_negative_cash(self):
        for v in ("-","", "-1","NaN","1e-2"):
            with self.assertRaises(ValueError):
                amount(v)
        with self.assertRaises(ValueError):
            parse_day("112/02/30")
