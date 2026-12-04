import unittest
from scripts import v110_tpex_sector_source_pilot as h

class SourcePilot(unittest.TestCase):
    def test_roc_and_iso(self):
        self.assertEqual(h.date_cell("112/7/3"),"2023-07-03")
        self.assertEqual(h.date_cell("2023-07-04"),"2023-07-04")
        for v in ("3","07/03","112/02/30","平均",""):
            self.assertIsNone(h.date_cell(v))

    def test_reference_dates(self):
        raw="日期,類股甲\n110/11/22,1\n110/11/23,2\n110/11/24,3\n平均,2\n".encode("utf-8-sig")
        r=h.inspect(raw,"2021-11",["2021-11-23","2021-11-24"])
        self.assertEqual(r["status"],"DATE_ROWS_MATCHED_SCHEMA_REVIEW")
        self.assertEqual(r["matched_dates"],2)
        self.assertEqual(r["outside_reference_dates"],["2021-11-22"])
        self.assertEqual(r["sector_price_rows_admitted"],0)
        self.assertFalse(r["source_origin_authenticated"])

    def test_cp950(self):
        r=h.inspect("日期,類股\n112/7/3,100\n".encode("cp950"),"2023-07",["2023-07-03"])
        self.assertEqual(r["encoding"],"cp950")
        self.assertEqual(r["matched_dates"],1)

    def test_day_only_not_inferred(self):
        r=h.inspect(b"day,index\n3,100\n","2023-07",["2023-07-03"])
        self.assertEqual(r["status"],"SOURCE_REVIEW")
        self.assertEqual(r["matched_dates"],0)

    def test_duplicate_and_wrong_month(self):
        r=h.inspect(b"2023-07-03,1\n2023-07-03,2\n2023-08-01,3\n","2023-07",["2023-07-03","2023-07-04"])
        self.assertEqual(r["status"],"SOURCE_REVIEW")
        self.assertEqual(r["duplicate_date_rows"],["2023-07-03"])
        self.assertEqual(r["outside_month_dates"],["2023-08-01"])
        self.assertEqual(r["missing_dates"],["2023-07-04"])

    def test_html_and_limits(self):
        for raw in (b"<html>error</html>", b"{}", b"", b"x"*(h.MAX_BYTES+1)):
            with self.assertRaises(ValueError):
                h.inspect(raw,"2023-07",["2023-07-03"])

if __name__=="__main__":unittest.main()
