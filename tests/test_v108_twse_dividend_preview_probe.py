import json
import unittest
from pathlib import Path
from unittest.mock import patch
from scripts import v108_twse_dividend_preview_probe as v

LO,HI="2023-07-01","2023-07-31"
A=("twse","1101","2023-07-11","CASH_DIVIDEND_CANDIDATE")
def row(code="1101",day="112年07月11日",kind="息",cash="0.499719"):
    return [day,code,kind,"0","0","0",cash,"FUTURE_VALUE"]
def raw(rows,fields=None,wrapped=False):
    t={"fields":list(v.FIELDS)+["最近一次申報每股(單位)盈餘"] if fields is None else fields,"data":rows}
    return json.dumps({"stat":"OK",**({"tables":[t]} if wrapped else t)},ensure_ascii=False).encode()

class Preview(unittest.TestCase):
    def test_plan_and_pins(self):
        self.assertEqual(len(v.PLAN),4)
        self.assertEqual(v.params(LO,HI),{"startDate":"20230701","endDate":"20230731","response":"json"})
        self.assertRegex(v.PARENT_SHA,r"^[a-f0-9]{64}$")
    def test_exact_match_and_whitelist(self):
        for wrapped in (False,True):
            x=v.inspect(raw([row()],wrapped=wrapped),LO,HI,{A})
            self.assertEqual(x["matched_identities"],1)
            self.assertEqual(x["candidate_rows"][0]["variants"][0]["現金股利"],"0.499719")
            self.assertNotIn("FUTURE_VALUE",json.dumps(x))
            self.assertFalse(x["candidate_rows"][0]["model_admitted"])
    def test_outside_window_blocks_all(self):
        x=v.inspect(raw([row(),row(day="115年12月04日")]),LO,HI,{A})
        self.assertEqual(x["status"],"OUTSIDE_WINDOW_REVIEW")
        self.assertEqual(x["matched_identities"],0)
    def test_no_match_and_empty(self):
        self.assertEqual(v.inspect(b'{"stat":"no data"}',LO,HI,{A})["status"],"UNVERIFIED_STATUS")
        self.assertEqual(v.inspect(raw([]),LO,HI,{A})["status"],"EMPTY_UNVERIFIED")
    def test_conflict_and_unknown(self):
        x=v.inspect(raw([row(),row(cash="0.5")]),LO,HI,{A})
        self.assertEqual(x["candidate_rows"][0]["status"],"AMOUNT_REVIEW")
        x=v.inspect(raw([row(cash="待公告")]),LO,HI,{A})
        self.assertIsNone(x["candidate_rows"][0]["variants"][0]["現金股利"])
    def test_kind_and_issuer_scope(self):
        x=v.inspect(raw([row(kind="權"),row(code="1589"),row(code="1808"),row(code="0050")]),LO,HI,{A})
        self.assertEqual(x["matched_identities"],0)
        self.assertEqual(x["eligible_rows"],1)
    def test_schema_and_width(self):
        with self.assertRaisesRegex(ValueError,"SCHEMA"):
            v.inspect(raw([],fields=list(v.FIELDS[:-1])),LO,HI,{A})
        with self.assertRaisesRegex(ValueError,"ROW_WIDTH"):
            v.inspect(raw([row()[:-1]]),LO,HI,{A})
    def test_parent_tamper(self):
        with patch.object(v.p,"read_bounded",return_value=b"{}"),self.assertRaisesRegex(ValueError,"V108E_PARENT_SHA"):
            v.gate(Path("."))

if __name__=="__main__":unittest.main()
