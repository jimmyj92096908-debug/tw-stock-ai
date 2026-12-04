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
if __name__=="__main__":unittest.main()
