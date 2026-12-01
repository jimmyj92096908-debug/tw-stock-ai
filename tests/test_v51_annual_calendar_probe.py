import json
import tempfile
import unittest
from pathlib import Path
from scripts.v51_annual_calendar_probe import parse_schedule,planned_tail,probe,params,OPEN_NAMES

def body():
    rows=[["2026-01-01","元旦","放假"],["2026-01-02","國曆新年開始交易日","開始交易"],
          ["2026-02-11","農曆春節前最後交易日","次日市場無交易"],
          ["2026-02-12","市場無交易，僅辦理結算交割作業",""],
          ["2026-02-13","市場無交易，僅辦理結算交割作業",""],
          ["2026-02-23","農曆春節後開始交易日","開始交易"],
          ["2026-04-03","假期","補假"],["2026-05-01","勞動節","放假"],
          ["2026-10-09","國慶日","補假"],["2026-12-25","行憲紀念日","放假"]]
    return {"stat":"ok","date":"20260101","title":"115 年市場開休市日期","queryYear":2026,
            "fields":["日期","名稱","說明"],"data":rows,"total":len(rows)}

def raw(obj):
    return json.dumps(obj,ensure_ascii=False).encode()

class AnnualCalendar(unittest.TestCase):
    def test_settlement_and_open_annotations(self):
        s=parse_schedule(raw(body()),2026)
        self.assertIn("2026-02-12",s["planned_closed_dates"])
        self.assertIn("2026-02-11",s["named_open_dates"])
        self.assertEqual(planned_tail(s,"2026-12-24","2026-12-28"),["2026-12-24","2026-12-28"])
    def test_wrong_year_rejected(self):
        obj=body()
        obj["queryYear"]=2027
        with self.assertRaisesRegex(ValueError,"SCHEDULE_RETURNED_YEAR_MISMATCH"):
            parse_schedule(raw(obj),2026)
    def test_unknown_row_and_duplicate_date(self):
        obj=body()
        obj["data"][6][2]="待確認"
        with self.assertRaisesRegex(ValueError,"SCHEDULE_UNCLASSIFIED_ROW"):
            parse_schedule(raw(obj),2026)
        obj=body()
        obj["data"][6][0]=obj["data"][5][0]
        with self.assertRaisesRegex(ValueError,"SCHEDULE_DATE_ORDER_OR_YEAR"):
            parse_schedule(raw(obj),2026)
    def test_schema_and_cross_year(self):
        obj=body()
        obj["total"]=0
        with self.assertRaisesRegex(ValueError,"SCHEDULE_SCHEMA"):
            parse_schedule(raw(obj),2026)
        with self.assertRaises(ValueError):
            planned_tail(parse_schedule(raw(body()),2026),"2026-12-31","2027-01-04")
    def test_probe_retains_wrong_year_evidence(self):
        obj=body()
        obj["queryYear"]=2027
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)
            out=root/"report.json"
            calls=[]
            def fetch(u,p):
                calls.append(p)
                return raw(obj)
            r=probe(root,out,2026,fetcher=fetch)
            self.assertEqual(calls,[params(2026)])
            self.assertEqual(r["status"],"ANNUAL_SCHEDULE_PROBE_BLOCKED")
            self.assertEqual(r["returned_year_fields"]["queryYear"],2027)
            self.assertTrue((root/"report"/"twse-annual.response.json").exists())
            self.assertFalse(r["live_scheduler_enabled"])
            with self.assertRaises(ValueError):
                probe(root,out,2026,fetcher=fetch)
            self.assertEqual(len(calls),1)
