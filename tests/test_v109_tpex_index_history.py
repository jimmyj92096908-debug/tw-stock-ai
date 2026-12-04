import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from scripts import v109_tpex_index_history as v

M="2024-06"
D="2024-06-03"
def raw(rows=None,fields=None,wrapped=True,stat="ok"):
    t={"fields":fields or ["日期","開盤指數","收盤指數"],"data":rows if rows is not None else [["2024/06/03","250","251.23"]]}
    return json.dumps({"stat":stat,**({"tables":[t]} if wrapped else t)},ensure_ascii=False).encode()

class History(unittest.TestCase):
    def test_pins_plan(self):
        self.assertRegex(v.PARENT_SHA,r"^[a-f0-9]{64}$")
        self.assertEqual(len(v.PLAN),61)
        self.assertEqual(len(set(v.PLAN)),61)
        self.assertEqual(v.PLAN[:3],v.PILOT)
        self.assertEqual(v.params(M),{"date":"2024/06/01","response":"json"})
    def test_parse(self):
        for wrapped in (True,False):
            x=v.parse(raw(wrapped=wrapped),M,{D})
            self.assertEqual(x["closes"],{D:"251.23"})
    def test_roc_and_numeric(self):
        x=v.parse(raw([["113/06/03",250,251.23]]),M,{D})
        self.assertEqual(x["closes"],{D:"251.23"})
    def test_boundary(self):
        x=v.parse(raw([["2021/11/22","100","101"],["2021/11/23","101","102"]]),"2021-11",{"2021-11-23"})
        self.assertEqual(x["outside_frozen_interval_dates"],["2021-11-22"])
        self.assertEqual(x["reference_rows"],1)
    def test_wrong_month_and_duplicate(self):
        for rows in ([["2024/07/01","250","251"]],[["2024/06/03","250","251"]]*2):
            with self.assertRaisesRegex(ValueError,"MONTH_OR_DUPLICATE"):v.parse(raw(rows),M,{D})
    def test_missing_extra_and_weekend(self):
        for expected in (set(),{D,"2024-06-04"}):
            with self.assertRaisesRegex(ValueError,"REFERENCE_DATE_MISMATCH"):v.parse(raw(),M,expected)
        with self.assertRaisesRegex(ValueError,"WEEKEND"):
            v.parse(raw([["2024/06/01","250","251"]]),M,set())
    def test_schema(self):
        for fields,code in ((["日期","開盤指數","不明"],"INDEX_FIELDS"),(["日期","收盤指數","收盤"],"INDEX_FIELDS"),(["日期","日期","收盤"],"SCHEMA")):
            x=v.profile(raw(fields=fields),M,{D})
            self.assertEqual(x["status"],"SOURCE_REVIEW")
            self.assertEqual(x["error_code"],code)
            self.assertEqual(x["observed_tables"][0]["fields"],fields)
    def test_values(self):
        for value in ("0","-1","NaN","2,51",None,True):
            self.assertEqual(v.profile(raw([["2024/06/03","250",value]]),M,{D})["status"],"SOURCE_REVIEW")
    def test_job_tamper(self):
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/M
            x=v.save_job(path,M,raw(),{D})
            self.assertEqual(x,v.read_job(path,M,{D}))
            (path/"source.raw").write_bytes(b"{}")
            with self.assertRaisesRegex(ValueError,"RECEIPT_PARITY"):v.read_job(path,M,{D})
    def test_batch_resume_and_stop(self):
        cal=["2021-11-23",D,"2026-11-27"]
        calls=[]
        def fetch(m):
            calls.append(m)
            if len(calls)==3:return b"{}"
            day=next(d for d in cal if d[:7]==m)
            return raw([[day,"250","251"]])
        with tempfile.TemporaryDirectory() as tmp:
            store=Path(tmp)
            kw=dict(fetcher=fetch,pause=lambda _:None,disk_usage=lambda _:type("Disk",(),{"free":2**40})())
            a=v.batch(store,cal,2,**kw)
            self.assertEqual(a["new_saved_months"],2)
            self.assertEqual(a["matched_reference_sessions"],2)
            b=v.batch(store,cal,2,**kw)
            self.assertEqual(b["status"],"V109D_SOURCE_REVIEW")
            self.assertEqual(b["previous_saved_months"],2)
            self.assertEqual(b["saved_months"],3)
            c=v.batch(store,cal,2,**kw)
            self.assertEqual(c["http_request_attempts"],0)
            self.assertEqual(len(calls),3)
    def test_limits_and_transport(self):
        with tempfile.TemporaryDirectory() as tmp:
            store=Path(tmp)
            with self.assertRaisesRegex(ValueError,"REQUEST_BUDGET"):v.batch(store,[],13)
            def fail(m):raise OSError("test")
            x=v.batch(store,[],1,fetcher=fail,disk_usage=lambda _:type("Disk",(),{"free":2**40})())
            self.assertEqual(x["status"],"V109D_SOURCE_REVIEW")
            self.assertEqual(x["saved_months"],0)
            self.assertEqual(x["http_request_attempts"],1)
    def observed(self,rows=None,title="櫃買指數(月查詢)",fields=None):
        return json.dumps({"stat":"ok","date":"20211101","tables":[{
            "title":title,"fields":fields or ["日期","開市","最高","最低","收市","漲/跌"],
            "data":rows if rows is not None else [
                ["2021/11/01","214.70","217.89","214.70","217.52","3.09"],
                ["2021/11/30","224.61","227.84","224.61","226.29","2.45"]]}]},ensure_ascii=False).encode()
    def test_observed_close_field(self):
        x=v.parse(self.observed(),"2021-11",{"2021-11-30"})
        self.assertEqual(x["close_field"],"收市")
        self.assertEqual(x["closes"],{"2021-11-30":"226.29"})
        self.assertEqual(x["outside_frozen_interval_dates"],["2021-11-01"])
    def test_observed_schema_identity(self):
        for data in (self.observed(title="其他"),self.observed(fields=["日期","開市","最高","最低","收市","其他"])):
            self.assertEqual(v.profile(data,"2021-11",{"2021-11-30"})["error_code"],"OBSERVED_INDEX_SCHEMA")
    def test_observed_ohlc(self):
        data=self.observed(rows=[["2021/11/30","224.61","225.00","224.61","226.29","2.45"]])
        self.assertEqual(v.profile(data,"2021-11",{"2021-11-30"})["error_code"],"INDEX_OHLC")
    def test_observed_cache_replay_without_network(self):
        with tempfile.TemporaryDirectory() as tmp:
            store=Path(tmp);day="2021-11-30"
            v.save_job(store/"2021-11","2021-11",self.observed(),{day})
            with patch.object(v,"fetch",side_effect=AssertionError("network")):
                x=v.batch(store,[day],0,fetcher=lambda _:self.fail("network"))
            self.assertEqual(x["previous_saved_months"],1)
            self.assertEqual(x["new_saved_months"],0)
            self.assertEqual(x["matched_months"],1)
            self.assertEqual(x["http_request_attempts"],0)
    def test_parent_pin(self):
        with patch.object(v.p,"read_bounded",return_value=b"{}"),self.assertRaisesRegex(ValueError,"V109C_PARENT_SHA"):
            v.gate(Path("."))

if __name__=="__main__":unittest.main()
