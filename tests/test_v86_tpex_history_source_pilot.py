import unittest
from scripts.v86_tpex_history_source_pilot import DATES,job,normalize_date,shape,validate_shape,check_status

D=DATES[1]

def rows(n=100,width=15):
    return [["0"]*width for _ in range(n)]

def fixture():
    return {"reportDate":"115/11/23","aaData":rows()}

class TpexHistoryProbe(unittest.TestCase):
    def test_explicit_success_status(self):
        for value in ("OK","ok"):
            self.assertEqual(check_status({"stat":value}),value)
        self.assertEqual(check_status({}),"ABSENT_LEGACY")
    def test_error_status_not_accepted(self):
        for value in ("error","no data","Ok","ok ","",None,True,0):
            with self.assertRaisesRegex(ValueError,"SOURCE_STATUS"):
                check_status({"stat":value})
    def test_success_status_not_date_override(self):
        obj=fixture()
        obj["stat"]="ok"
        self.assertEqual(check_status(obj),"ok")
        with self.assertRaisesRegex(ValueError,"SOURCE_DATE_MISMATCH"):
            validate_shape(shape(obj),DATES[0])
    def test_request_dates(self):
        for k in ("credit","sbl"):
            self.assertEqual(job(k,D)[1],{"l":"zh-tw","o":"json","d":"115/11/23"})
            self.assertEqual(job(k,DATES[0])[1]["d"],"115/12/02")
        self.assertNotEqual(job("credit",D)[0],job("sbl",D)[0])
    def test_request_outside_scope(self):
        for k,d in (("other",D),("credit","2026-11-24")):
            with self.assertRaisesRegex(ValueError,"JOB_SCOPE"):
                job(k,d)
    def test_date_formats(self):
        for s in ("115/11/23","2026/11/23","2026-11-23","1151123","20261123"):
            self.assertEqual(normalize_date(s),D)
    def test_bad_dates(self):
        for s in ("115/13/23","not a date","115112","2026-02-30"):
            with self.assertRaisesRegex(ValueError,"DATE_FORMAT"):
                normalize_date(s)
        with self.assertRaisesRegex(ValueError,"DATE_TYPE"):
            normalize_date(None)
    def test_legacy_without_header(self):
        s=shape(fixture())
        a=validate_shape(s,D)
        self.assertTrue(a["date_bound"])
        self.assertEqual(a["table_rows"],100)
        self.assertFalse(a["source_header_available"])
        self.assertFalse(a["column_mapping_approved"])
    def test_nested_table(self):
        obj={"date":"20261123","tables":[{"data":rows(2)},{"data":rows(200,19),"fields":[str(i) for i in range(19)]}]}
        a=validate_shape(shape(obj),D)
        self.assertEqual(a["table_width"],19)
        self.assertTrue(a["source_header_available"])
        self.assertFalse(a["column_mapping_approved"])
    def test_latest_snapshot_rejected(self):
        with self.assertRaisesRegex(ValueError,"SOURCE_DATE_MISMATCH"):
            validate_shape(shape(fixture()),DATES[0])
    def test_conflicting_date_metadata(self):
        obj=fixture()
        obj["date"]="20261202"
        with self.assertRaisesRegex(ValueError,"SOURCE_DATE_MISMATCH"):
            validate_shape(shape(obj),D)
    def test_missing_date(self):
        with self.assertRaisesRegex(ValueError,"DATE_EVIDENCE_MISSING"):
            validate_shape(shape({"aaData":rows()}),D)
    def test_empty_and_ambiguous(self):
        for obj in ({"date":D,"data":[]},{"date":D,"data":rows(),"aaData":rows()}):
            with self.assertRaisesRegex(ValueError,"SOURCE_TABLE_AMBIGUOUS_OR_EMPTY"):
                validate_shape(shape(obj),D)
    def test_width_drift(self):
        obj=fixture()
        obj["aaData"][0]=["0"]*16
        with self.assertRaisesRegex(ValueError,"ROW_WIDTH_DRIFT"):
            validate_shape(shape(obj),D)
    def test_header_width(self):
        obj=fixture()
        obj["fields"]=["field"]
        with self.assertRaisesRegex(ValueError,"HEADER_WIDTH"):
            validate_shape(shape(obj),D)
    def test_invalid_table_container(self):
        for obj in ({"tables":{}},{"tables":[None]},{"data":{}},{"data":rows(6001)}):
            with self.assertRaises(ValueError):
                shape(obj)
    def test_shape_no_row_data(self):
        obj=fixture()
        obj["aaData"][0][0]="PRIVATE_TEST_TICKER"
        self.assertNotIn("PRIVATE_TEST_TICKER",repr(shape(obj)))

if __name__=="__main__":
    unittest.main()
