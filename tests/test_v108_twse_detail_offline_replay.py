import unittest
import json
from pathlib import Path
from unittest.mock import patch
from scripts import v108_twse_detail_offline_replay as v

A=v.g.PLAN[0]
B=v.g.PLAN[1]
FIELDS=["股票代號","股票名稱","（每股配發現金股利）除息","除權息日期","最近一次申報每股盈餘"]
ROW=["1101","台泥","0.99928258","111年07月21日","FUTURE_VALUE"]

def raw(rows,fields=FIELDS,stat="ok"):
    return json.dumps({"stat":stat,"fields":fields,"data":rows},ensure_ascii=False).encode()

class Replay(unittest.TestCase):
    def test_pins(self):
        for h in (v.PARENT_SHA,*v.HASHES):self.assertRegex(h,r"^[0-9a-f]{64}$")
        self.assertEqual(len(set(v.HASHES)),4)
    def test_lowercase_replay_and_whitelist(self):
        data=raw([ROW])
        self.assertEqual(v.g.profile(data,A)["status"],"UNVERIFIED_STATUS")
        x=v.profile(data,A)
        self.assertEqual(x["status"],"EXPLICIT_CASH_FIELD_CANDIDATE")
        self.assertEqual(x["source_stat"],"ok")
        self.assertTrue(x["lowercase_status_accepted"])
        self.assertTrue(x["response_date_verified"])
        self.assertNotIn("FUTURE_VALUE",json.dumps(x))
        self.assertFalse(x["model_admitted"])
    def test_uppercase_and_other_status(self):
        self.assertEqual(v.profile(raw([ROW],stat="OK"),A)["status"],"EXPLICIT_CASH_FIELD_CANDIDATE")
        self.assertEqual(v.profile(raw([ROW],stat="oK"),A)["status"],"UNVERIFIED_STATUS")
    def test_no_date_echo(self):
        x=v.profile(raw([ROW[:3]],FIELDS[:3]),A)
        self.assertFalse(x["response_date_verified"])
        self.assertIsNone(x["historical_available_at"])
    def test_date_and_issuer_mismatch(self):
        self.assertEqual(v.profile(raw([ROW]),B)["status"],"DATE_MISMATCH")
        self.assertEqual(v.profile(raw([["2330"]+ROW[1:]]),A)["status"],"ISSUER_MISMATCH")
    def test_schema_review_retains_headers(self):
        x=v.profile(raw([ROW[:-1]]),A)
        self.assertEqual(x["status"],"SCHEMA_REVIEW")
        self.assertEqual(x["observed_fields"],FIELDS)
        self.assertNotIn("whitelisted_source_fields",x)
    def test_cash_check(self):
        x={"status":"EXPLICIT_CASH_FIELD_CANDIDATE","cash_per_share_candidate":"2"}
        y={"prior_close_candidate":"50","reference_price_candidate":"48"}
        self.assertEqual(v.cash_check(B,x,y),"EXACT")
        self.assertEqual(v.cash_check(A,x,y),"NON_CASH_ONLY_EVENT")
        self.assertEqual(v.cash_check(B,x,{**y,"reference_price_candidate":"48.004"}),"WITHIN_HALF_CENT")
        self.assertEqual(v.cash_check(B,x,{**y,"reference_price_candidate":"48.01"}),"DIFFERS")
        self.assertEqual(v.cash_check(B,x,{}),"INCOMPLETE_OR_INVALID")
        self.assertEqual(v.cash_check(B,{"status":"SCHEMA_REVIEW"},y),"NO_EXPLICIT_CASH")
    def test_parent_tamper(self):
        with patch.object(v.p,"read_bounded",return_value=b"{}"),self.assertRaisesRegex(ValueError,"V108G_PARENT_SHA"):
            v.parent_gate(Path("."))

if __name__=="__main__":unittest.main()
