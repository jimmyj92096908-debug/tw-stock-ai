import csv
import io
import unittest
from scripts.v51_mops_observed_cash import HEADER, review

def row(sid="3416",day="2023/06/30",cash="4.76385498"):
    return [sid,"融程電","111年","2023/07/08","","","",cash,"","",day,"2023/07/21",
            "","","","100,000","2023/06/20","16:58:45","新台幣10.0000元"]

def raw(*rows,header=HEADER):
    s=io.StringIO()
    w=csv.writer(s)
    w.writerow(header)
    w.writerows(rows)
    return s.getvalue().encode("cp950")

class ObservedCash(unittest.TestCase):
    def test_precision_and_blanks(self):
        x=review(raw(row()))
        self.assertEqual(x["candidate_count"],1)
        r=x["candidates"][0]
        self.assertEqual(r["reported_common_cash_component_sum"],"4.76385498")
        self.assertEqual(r["cash_components_reported"],["4.76385498",None,None])
        self.assertFalse(r["exact_exchange_match"])
        self.assertTrue(r["blank_components_not_verified_zero"])
        self.assertEqual(x["approved_training_rows"],0)
    def test_two_components(self):
        r=row("3045",cash="4")
        r[8]="0.3"
        x=review(raw(r))
        self.assertEqual(x["exact_exchange_matches"],1)
    def test_duplicate_no_selection(self):
        x=review(raw(row(),row()))
        self.assertEqual(x["candidate_count"],0)
        self.assertEqual(len(x["unresolved"]),24)
    def test_special_and_stock_and_capital(self):
        for i in (4,9,12):
            r=row()
            r[i]="1"
            self.assertEqual(review(raw(r))["candidate_count"],0)
    def test_invalid_dates_and_missing_cash(self):
        for i,v in ((7,""),(11,"2023/06/01"),(17,"bad"),(15,"0")):
            r=row()
            r[i]=v
            self.assertEqual(review(raw(r))["candidate_count"],0)
    def test_excluded_and_wrong_date(self):
        x=review(raw(row("1589"),row("1101B"),row(day="2023/06/29")))
        self.assertEqual(x["candidate_count"],0)
        self.assertEqual(x["inventory"]["excluded_1589"],1)
        self.assertEqual(x["inventory"]["non_four_digit_codes"],1)
    def test_header_drift(self):
        with self.assertRaises(ValueError):
            review(raw(row(),header=HEADER[:-1]))
        changed=list(HEADER)
        changed[8]="changed"
        with self.assertRaises(ValueError):
            review(raw(changed,row()))
    def test_identical_repeated_header_keeps_record_numbers(self):
        x=review(raw(HEADER,row(),HEADER))
        self.assertEqual(x["header_record_numbers"],[1,2,4])
        self.assertEqual(x["non_header_csv_records"],1)
        self.assertEqual(x["candidates"][0]["source_record_number"],3)
        self.assertEqual(x["inventory"]["repeated_header_records"],2)
    def test_duplicate_event_across_headers_still_unresolved(self):
        x=review(raw(row(),HEADER,row()))
        self.assertEqual(x["candidate_count"],0)
        r=next(r for r in x["unresolved"] if r["stock_id"]=="3416")
        self.assertEqual(r["matching_records"],[2,4])
