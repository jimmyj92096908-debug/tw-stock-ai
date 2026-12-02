import unittest
from datetime import datetime,timezone
from scripts.v73_observed_factor_fusion import (
    timestamp,number,observation,finance_row,combine,FIELDS)
from scripts.v51_dashboard_fundamentals import cutoff
from scripts.v51_dashboard_valuation import PINS

ARCHIVE=timestamp("2026-12-01T14:00:00+00:00")
TD=timestamp("2026-12-01T18:48:55.018762+00:00")

def row(m="twse",s="2330"):
    return {"market":m,"stock_id":s,
            "values":["10","2","40","1.5","15","2","3"],
            "source_times":{
                "revenue":{"period":"2026-10-31","first_seen":"2026-11-21T12:00:00+08:00"},
                "income":{"period":"2026-09-30","first_seen":"2026-11-21T12:00:00+08:00"},
                "balance":{"period":"2026-09-30","first_seen":"2026-11-21T12:00:00+08:00"},
                "valuation":{"report_date":"2026-12-01","captured_at_utc":PINS[m][2],
                             "raw_sha256":PINS[m][0],"close_crosschecked":m=="twse"}}}

def ownership():
    return {"as_of_date":"2026-11-27","big_pct":"60","mega_pct":"30","small_pct":"15"}

class Fusion(unittest.TestCase):
    def test_timestamp_naive_rejected(self):
        with self.assertRaisesRegex(ValueError,"TIMEZONE"):
            timestamp("2026-12-01T09:00:00")
    def test_bad_numeric(self):
        for v in ("NaN","Infinity","1e31",3):
            with self.assertRaises(ValueError):
                number(v)
    def test_archive_not_backdated(self):
        r=finance_row(row(),ARCHIVE,cutoff("2026-12-01"))
        self.assertTrue(all(v["value"] is None and v["status"]=="NOT_YET_LOCALLY_AVAILABLE" for v in r.values()))
    def test_next_cutoff(self):
        r=finance_row(row(),ARCHIVE,cutoff("2026-12-02"))
        self.assertTrue(all(v["status"]=="CANDIDATE" for v in r.values()))
        self.assertEqual(r["pe"]["available_not_before_utc"],ARCHIVE.isoformat())
    def test_tdcc_seen_after_archive(self):
        a=observation("tdcc_big_pct","60",TD,ARCHIVE,cutoff("2026-12-02"))
        self.assertEqual(a["available_not_before_utc"],TD.isoformat())
    def test_no_source_time(self):
        with self.assertRaisesRegex(ValueError,"MISSING_SOURCE_TIME"):
            observation("pe","12",None,ARCHIVE,cutoff("2026-12-02"))
    def test_no_imputation(self):
        r=row()
        r["values"][1]=None
        a=finance_row(r,ARCHIVE,cutoff("2026-12-02"))
        self.assertIsNone(a["eps_ytd"]["value"])
        self.assertEqual(a["eps_ytd"]["status"],"MISSING_NUMERIC")
    def test_tpex_price_limitation(self):
        a=finance_row(row("tpex"),ARCHIVE,cutoff("2026-12-02"))
        self.assertEqual(a["pe"]["status"],"CANDIDATE_PRICE_CROSSCHECK_UNAVAILABLE")
        self.assertEqual(a["eps_ytd"]["status"],"CANDIDATE")
    def test_future_period(self):
        r=row()
        r["source_times"]["income"]["period"]="2026-12-31"
        with self.assertRaisesRegex(ValueError,"FINANCIAL_CLOCK"):
            finance_row(r,ARCHIVE,cutoff("2026-12-02"))
    def test_valuation_receipt_drift(self):
        r=row()
        r["source_times"]["valuation"]["raw_sha256"]="0"*64
        with self.assertRaisesRegex(ValueError,"VALUATION_PIN"):
            finance_row(r,ARCHIVE,cutoff("2026-12-02"))
    def test_combine_conservation(self):
        r,s=combine([row(),row("tpex","3290")],{("twse","2330"):ownership()},
                    ARCHIVE,TD,cutoff("2026-12-02"))
        self.assertEqual(s["all_ten_numeric"],1)
        self.assertEqual(s["all_ten_standard_candidates"],1)
        self.assertEqual(set(r[0]["factors"]),set(FIELDS))
        self.assertEqual(s["by_factor"]["tdcc_big_pct"],{"CANDIDATE":1,"TDCC_SOURCE_QUARANTINED_OR_MISSING":1})
    def test_mismatched_roster(self):
        with self.assertRaisesRegex(ValueError,"ROSTER_SCOPE"):
            combine([row()],{("tpex","2330"):ownership()},ARCHIVE,TD,cutoff("2026-12-02"))
    def test_exclusion(self):
        with self.assertRaisesRegex(ValueError,"IDENTITY"):
            finance_row(row(s="1589"),ARCHIVE,cutoff("2026-12-02"))
    def test_invalid_ownership(self):
        t=ownership()
        t["big_pct"]="101"
        with self.assertRaisesRegex(ValueError,"TDCC_VALUE"):
            combine([row()],{("twse","2330"):t},ARCHIVE,TD,cutoff("2026-12-02"))

if __name__=="__main__":
    unittest.main()
