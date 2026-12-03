import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from scripts import v107_resumable_notice_history as v

def tw(rows,fields=("證券代號","公告日期")):
    return json.dumps({"stat":"OK","fields":list(fields),"data":rows},ensure_ascii=False).encode()

class MonthlyHistory(unittest.TestCase):
    def test_month_count(self):
        self.assertEqual(len(v.months()),61)
        self.assertEqual(len(v.months())*len(v.p.URLS),244)
    def test_bounds(self):
        self.assertEqual(v.bounds("2021-11"),("2021-11-23","2021-11-30"))
        self.assertEqual(v.bounds("2026-11"),("2026-11-01","2026-11-27"))
        self.assertEqual(v.bounds("2024-02"),("2024-02-01","2024-02-29"))
    def test_outside(self):
        for x in ("2021-10","2026-12","2024-2"):
            with self.assertRaisesRegex(ValueError,"MONTH_SCOPE"):
                v.bounds(x)
    def test_jobs(self):
        self.assertEqual(v.job("twse","disposition","2023-03")[1]["startDate"],"20230301")
        self.assertEqual(v.job("tpex","attention","2023-03")[1]["endDate"],"112/03/31")
    def test_tw_attention(self):
        x=v.tw_attention(tw([["2330","112/03/06"],["2330","112/03/06"],["1589","112/03/07"]]),"2023-03-01","2023-03-31",("證券代號","公告日期"))
        self.assertEqual(x["source_rows"],3)
        self.assertEqual(x["duplicate_security_date_rows"],1)
        self.assertEqual(x["four_digit_candidates"],2)
        self.assertFalse(x["query_date_echo_independently_verified"])
    def test_official_attention_date_header(self):
        fields=("編號","證券代號","證券名稱","累計次數","注意交易資訊","日期","收盤價","本益比")
        raw=tw([[1,"2330","台積電",1,"測試","112/03/06","500","20"]],fields)
        x=v.tw_attention(raw,"2023-03-01","2023-03-31",fields)
        self.assertEqual(x["rows_by_announcement_date"],{"2023-03-06":1})
        self.assertEqual(x["four_digit_candidates"],1)
    def test_generic_date_requires_attention_anchors(self):
        with self.assertRaisesRegex(ValueError,"TW_ATTENTION_SCHEMA_REVIEW"):
            v.tw_table(tw([["2330","112/03/06"]],("證券代號","日期")))
    def test_ambiguous_date_alias_rejected(self):
        fields=("編號","證券代號","證券名稱","累計次數","注意交易資訊","日期","收盤價","本益比","公告日期")
        raw=tw([[1,"2330","台積電",1,"測試","112/03/06","500","20","112/03/06"]],fields)
        with self.assertRaisesRegex(ValueError,"TW_ATTENTION_SCHEMA_REVIEW"):
            v.tw_table(raw)
    def test_dotted_roc_attention_date(self):
        fields=("編號","證券代號","證券名稱","累計次數","注意交易資訊","日期","收盤價","本益比")
        raw=tw([[1,"2330","台積電",1,"測試","112.03.06","500","20"]],fields)
        x=v.tw_attention(raw,"2023-03-01","2023-03-31",fields)
        self.assertEqual(x["rows_by_announcement_date"],{"2023-03-06":1})
        self.assertEqual(v.tw_attention_date("115.11.27"),"2026-11-27")
    def test_attention_date_strict(self):
        for x in ("112.03/06","112.02.30","2023.03.06","112.3.06","112.03.06 ",1120306,None):
            with self.subTest(x=x),self.assertRaises(ValueError):
                v.tw_attention_date(x)
        self.assertEqual(v.tw_attention_date("113.02.29"),"2024-02-29")
    def test_dotted_date_out_of_window(self):
        with self.assertRaisesRegex(ValueError,"ATTENTION_DATE_OUTSIDE"):
            v.tw_attention(tw([["2330","112.02.28"]]),"2023-03-01","2023-03-31",("證券代號","公告日期"))
    def test_tw_schema_drift(self):
        with self.assertRaisesRegex(ValueError,"TW_ATTENTION_FIELD_DRIFT"):
            v.tw_attention(tw([["2330","112/03/06"]]),"2023-03-01","2023-03-31",("證券代號","公布日期"))
    def test_tw_outside(self):
        with self.assertRaisesRegex(ValueError,"ATTENTION_DATE_OUTSIDE"):
            v.tw_attention(tw([["2330","112/02/28"]]),"2023-03-01","2023-03-31",("證券代號","公告日期"))
    def test_disposition_month_scope(self):
        raw=json.dumps({"stat":"OK","title":"公布處置有價證券資訊 (112/03/01 至 112/03/31)","fields":list(v.semantic.TW),"data":[]},ensure_ascii=False).encode()
        self.assertEqual(v.parse("twse","disposition","2023-03",raw,())["source_rows"],0)
        with self.assertRaisesRegex(ValueError,"SCOPE"):
            v.semantic.parse("twse",raw,"2023-03-01","2023-03-31")
        with self.assertRaisesRegex(ValueError,"HISTORY_SCOPE"):
            v.semantic.parse("twse",raw,"2023-03-01","2023-04-01",history=True)
    def run_mock(self,root,fetch,months=("2023-03",),output="r.json"):
        folder=root/"pilot";folder.mkdir(exist_ok=True)
        recent=root/"recent";recent.mkdir(exist_ok=True)
        with patch.object(v,"baseline",return_value=()),patch.object(v,"parse",return_value={"source_rows":1}),patch.object(v,"fetch",side_effect=fetch) as f,patch.object(v.time,"sleep"):
            report=v.run(root,folder,recent,list(months),root/output)
            return report,f.call_count
    def test_resume_no_duplicate_http(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            a,n=self.run_mock(root,lambda *a:b"source")
            self.assertEqual(n,4)
            self.assertEqual(a["all_four_parsed_months"],1)
            b,n=self.run_mock(root,lambda *a:b"source",output="r2.json")
            self.assertEqual(n,0)
            self.assertEqual(b["parsed_source_month_jobs"],4)
    def test_block_and_no_retry(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            def bad(*a):raise ValueError("SOURCE_REVIEW")
            a,n=self.run_mock(root,bad)
            self.assertEqual(n,1)
            self.assertEqual(a["status"],"V107D_BATCH_BLOCKED")
            b,n=self.run_mock(root,lambda *a:b"source",output="r2.json")
            self.assertEqual(n,0)
            self.assertEqual(b["status"],"V107D_BATCH_BLOCKED")
    def test_tamper_stops_batch(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            self.run_mock(root,lambda *a:b"source")
            (root/v.STORE/"2023-03-twse-attention"/"source.raw").write_bytes(b"modified")
            a,n=self.run_mock(root,lambda *a:b"source",months=("2023-04",),output="r2.json")
            self.assertEqual(n,0)
            self.assertEqual(a["blocked"][0]["error_code"],"RAW_HASH")
    def test_batch_limit(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            a,n=self.run_mock(root,lambda *a:b"source",months=("2023-03","2024-06","2026-11"))
            self.assertEqual(n,12)
            self.assertEqual(a["parsed_source_month_jobs"],12)
            self.assertFalse(a["historical_coverage_verified"])
            self.assertFalse(a["trade_authorized"])
            self.assertEqual(a["model_release"],"BLOCKED")

if __name__=="__main__":unittest.main()
