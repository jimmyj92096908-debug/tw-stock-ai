import json
import unittest
from pathlib import Path
from unittest.mock import patch
from scripts import v108_twse_detail_probe as v

A=v.PLAN[0]
FIELDS=["股票代號","股票名稱","（每股配發現金股利）除息","除權息日期"]
ROW=["1101","台泥","0.99928258","111年07月21日"]

def raw(rows,fields=FIELDS):
    return json.dumps({"stat":"OK","fields":fields,"data":rows},ensure_ascii=False).encode()

class DetailProbe(unittest.TestCase):
    def test_plan_and_query(self):
        self.assertEqual(len(v.PLAN),5)
        self.assertEqual(v.params(A),{"STK_NO":"1101","T1":"20220721","response":"json"})
        for h in (v.PARENT_SHA,v.SAME_RESPONSE):self.assertRegex(h,r"^[0-9a-f]{64}$")
    def test_explicit_cash_date(self):
        x=v.profile(raw([ROW]),A)
        self.assertEqual(x["status"],"EXPLICIT_CASH_FIELD_CANDIDATE")
        self.assertEqual(x["cash_per_share_candidate"],"0.99928258")
        self.assertTrue(x["response_date_verified"])
        self.assertFalse(x["model_admitted"])
    def test_date_not_echoed(self):
        x=v.profile(raw([ROW[:-1]],FIELDS[:-1]),A)
        self.assertEqual(x["status"],"EXPLICIT_CASH_FIELD_CANDIDATE")
        self.assertFalse(x["response_date_verified"])
        self.assertIsNone(x["historical_available_at"])
    def test_date_mismatch(self):
        self.assertEqual(v.profile(raw([ROW[:-1]+["112年07月11日"]]),A)["status"],"DATE_MISMATCH")
    def test_issuer_mismatch(self):
        self.assertEqual(v.profile(raw([["2330"]+ROW[1:]]),A)["status"],"ISSUER_MISMATCH")
    def test_missing_amount_not_inferred(self):
        x=v.profile(raw([ROW[:2]+["--"]+ROW[3:]]),A)
        self.assertEqual(x["status"],"AMOUNT_SCHEMA_REVIEW")
        self.assertIsNone(x["cash_per_share_candidate"])
    def test_zero_cash_is_candidate(self):
        self.assertEqual(v.profile(raw([ROW[:2]+["0"]+ROW[3:]]),A)["cash_per_share_candidate"],"0")
    def test_header_collision_and_width(self):
        with self.assertRaisesRegex(ValueError,"HEADER_COLLISION"):
            v.profile(raw([],["股票代號","股票 代號"]),A)
        with self.assertRaisesRegex(ValueError,"ROW_WIDTH"):
            v.profile(raw([ROW[:-1]]),A)
    def test_row_count_status(self):
        for rows in ([],[ROW,ROW]):
            self.assertEqual(v.profile(raw(rows),A)["status"],"ROW_COUNT_REVIEW")
        self.assertEqual(v.profile(b'{"stat":"no data"}',A)["status"],"UNVERIFIED_STATUS")
    def test_parent_tamper(self):
        with patch.object(v.p,"read_bounded",return_value=b"{}"),self.assertRaisesRegex(ValueError,"V108F_PARENT_SHA"):
            v.gate(Path("."))

if __name__=="__main__":unittest.main()
