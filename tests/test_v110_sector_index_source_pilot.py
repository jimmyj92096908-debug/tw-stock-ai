import json
import unittest
from datetime import date,timedelta
from pathlib import Path
from unittest.mock import patch
from scripts import v110_sector_index_source_pilot as v

DAY="2024-06-03"
BENCH=v.e.c.D("21000.50")
def payload():
    return {"stat":"OK","date":"20240603","tables":[
        {"title":"價格指數(臺灣證券交易所)","fields":["指數","收盤指數","漲跌百分比"],
         "data":[[v.BENCHMARK,"21,000.50","0.1"]]+[[s+"類指數","100.25","0.2"] for s in v.SECTORS[:12]]+
                [["未知指數","99","0.0"]]},
        {"title":"報酬指數","fields":["指數","收盤指數"],"data":[["水泥類指數","500"]]}]}
def raw(x=None):
    return json.dumps(payload() if x is None else x,ensure_ascii=False).encode()

class SectorPilot(unittest.TestCase):
    def test_parent_pin(self):
        self.assertRegex(v.PARENT_SHA,r"^[0-9a-f]{64}$")
        with patch.object(v.p,"read_bounded",return_value=b"{}"),self.assertRaisesRegex(ValueError,"V109E_PARENT_SHA"):
            v.gate(Path("."))
    def test_plan(self):
        cal=[(date(2021,1,1)+timedelta(days=j)).isoformat() for j in range(1216)]
        self.assertEqual(v.plan(cal),[cal[0],cal[608],cal[-1]])
        self.assertEqual(v.params(DAY),{"date":"20240603","type":"IND","response":"json"})
        with self.assertRaisesRegex(ValueError,"CALENDAR"):v.plan(cal[:-1])
    def test_price_only(self):
        x=v.parse(raw(),DAY,BENCH)
        self.assertEqual(x["sector_count"],12)
        self.assertEqual(x["sector_closes"]["水泥類指數"],"100.25")
        self.assertEqual(x["unclassified_index_labels"],["未知指數"])
        self.assertTrue(x["taiex_close_match"])
        self.assertFalse(x["model_admitted"])
        self.assertFalse(x["stock_membership_verified"])
    def test_wrong_date(self):
        x=payload();x["date"]="20240604"
        self.assertEqual(v.profile(raw(x),DAY,BENCH)["error_code"],"RESPONSE_DATE")
    def test_benchmark_mismatch(self):
        self.assertEqual(v.profile(raw(),DAY,BENCH+1)["error_code"],"TAIEX_CLOSE_PARITY")
    def test_ambiguous_table(self):
        x=payload();x["tables"].append(x["tables"][0])
        self.assertEqual(v.profile(raw(x),DAY,BENCH)["error_code"],"PRICE_TABLE")
    def test_duplicate_label(self):
        x=payload();x["tables"][0]["data"].append(x["tables"][0]["data"][1])
        self.assertEqual(v.profile(raw(x),DAY,BENCH)["error_code"],"DUPLICATE_INDEX")
    def test_value_and_width(self):
        for value,code in (("0","INDEX_VALUE"),("--","INDEX_NUMBER")):
            x=payload();x["tables"][0]["data"][1][1]=value
            self.assertEqual(v.profile(raw(x),DAY,BENCH)["error_code"],code)
        x=payload();x["tables"][0]["data"][1].pop()
        self.assertEqual(v.profile(raw(x),DAY,BENCH)["error_code"],"ROW_WIDTH")
    def test_insufficient_sector_labels(self):
        x=payload();x["tables"][0]["data"]=x["tables"][0]["data"][:5]
        self.assertEqual(v.profile(raw(x),DAY,BENCH)["error_code"],"SECTOR_COUNT")
    def test_schema_review_diagnostic(self):
        x=payload();x["tables"][0]["fields"][0]="不明"
        z=v.profile(raw(x),DAY,BENCH)
        self.assertEqual(z["status"],"SOURCE_REVIEW")
        self.assertEqual(z["error_code"],"INDEX_FIELDS")
        self.assertEqual(z["observed_tables"][0]["fields"][0],"不明")
        self.assertNotIn("sector_closes",z)
    def test_observed_multi_table_selection(self):
        x=payload()
        x["tables"][0]["title"]="113年06月03日 價格指數(臺灣證券交易所)"
        for title in ("價格指數(跨市場)","價格指數(臺灣指數公司)"):
            x["tables"].insert(0,{"title":title,"fields":["指數","收盤指數"],"data":[[v.BENCHMARK,"1"]]})
        x["tables"].append({})
        self.assertEqual(v.parse(raw(x),DAY,BENCH)["sector_count"],12)
    def test_dated_table_mismatch(self):
        x=payload()
        x["tables"][0]["title"]="113年06月04日 價格指數(臺灣證券交易所)"
        self.assertEqual(v.profile(raw(x),DAY,BENCH)["error_code"],"PRICE_TABLE")
    def test_prior_pin_and_raw_integrity(self):
        import tempfile
        day="2021-11-23";dates=[day,"2024-05-29","2026-11-27"]
        data=b"{}"+b" "*19757
        rec={"date":day,"source":v.URL,"params":v.params(day),"captured_at_utc":"2026-12-04T12:34:14.139933+00:00","bytes":19759,"sha256":v.p.sha(data)}
        report={"status":"V110A_SOURCE_REVIEW","parent_report_sha256":v.PARENT_SHA,"planned_dates":dates,
            "http_request_attempts":1,"matched_dates":0,"sector_candidate_rows":0,
            "approved_training_rows":0,"approved_total_return_rows":0,"model_fit_runs":0,"production_neon_writes":0,
            "line_messages_sent":0,"trade_authorized":False,"model_release":"BLOCKED",
            "results":[{**rec,"status":"SOURCE_REVIEW","error_code":"PRICE_TABLE"}]}
        with tempfile.TemporaryDirectory() as tmp:
            folder=Path(tmp)
            report_raw=raw(report)
            (folder/"report.json").write_bytes(report_raw)
            (folder/(day+".receipt.json")).write_bytes(raw(rec))
            (folder/(day+".raw.json")).write_bytes(data)
            with patch.object(v,"PRIOR_SHA",v.p.sha(report_raw)),patch.object(v,"FIRST_SHA",v.p.sha(data)):
                self.assertEqual(v.replay_first(folder,dates),(data,rec))
                (folder/(day+".raw.json")).write_bytes(b" "*19759)
                with self.assertRaisesRegex(ValueError,"PRIOR_RAW_HASH"):v.replay_first(folder,dates)
    def test_run_reuses_first_and_fetches_only_two(self):
        import tempfile
        cal=[(date(2021,11,23)+timedelta(days=j)).isoformat() for j in range(1216)]
        dates=v.plan(cal)
        def data(day):
            obj=payload();obj["date"]=day.replace("-","")
            return raw(obj)
        first=data(dates[0]);rec={"date":dates[0],"source":v.URL,"params":v.params(dates[0]),
            "captured_at_utc":"2026-12-04T12:34:14.139933+00:00","bytes":len(first),"sha256":v.p.sha(first)}
        calls=[]
        def fetch(day):
            calls.append(day);return data(day)
        parent={"calendar_sha256":"0"*64,"rows":[{"date":d,"taiex_metrics":{"close":"21000.50"}} for d in cal]}
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);prior=root/"prior";prior.mkdir();supp=root/"supp";supp.mkdir()
            out=root/"v110a-sector-pilot-test"
            with patch.object(v,"gate",return_value=parent),patch.object(v.e.b.a.e.d.a.h.g.f,"resolve_calendar",return_value=(cal,"supp")),patch.object(v,"replay_first",return_value=(first,rec)),patch.object(v.shutil,"disk_usage",return_value=type("Disk",(),{"free":2**40})()):
                r=v.run(root,root/"parent.json",supp,out,prior=prior,fetcher=fetch,pause=lambda _:None)
            self.assertEqual(calls,dates[1:])
            self.assertEqual(r["status"],"V110A_SECTOR_PILOT_COMPLETE")
            self.assertEqual(r["http_request_attempts"],2)
            self.assertEqual(r["replayed_dates"],1)
            self.assertEqual(r["matched_dates"],3)
            self.assertEqual((out/(dates[0]+".raw.json")).read_bytes(),first)
if __name__=="__main__":unittest.main()
