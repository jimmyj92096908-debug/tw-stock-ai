import json
import unittest
from pathlib import Path
from unittest.mock import patch
from scripts import v108_twse_detail_units as v

A=v.g.PLAN[0];B=v.g.PLAN[1];C=v.g.PLAN[2]
def raw(ident=A,cash="1 元／股",bonus="100 股",changes=None):
    row=[ident[1]+"  ","測試",cash,"0 股",bonus,"0 股","0 股","0 元／股","0 股","0 股","0 股","0 股"]
    for i,x in (changes or {}).items():row[i]=x
    return json.dumps({"stat":"ok","fields":list(v.FIELDS),"data":[row]},ensure_ascii=False).encode()
def source(prev="12",ref="10"):
    return {"prior_close_candidate":prev,"reference_price_candidate":ref}

class Units(unittest.TestCase):
    def test_observed_amount_strings(self):
        for raw,expected in (("0.999282 元／股","0.999282"),("0.499719 元／股","0.499719"),("0 元／股","0"),("2.75 元／股","2.75"),(" 2.75元/股 ","2.75")):
            self.assertEqual(v.parse_amount(raw,("元/股",)),v.D(expected))
    def test_unknown_unit_never_zero(self):
        for raw in ("0","--","NA","0 股","-1 元／股","NaN 元／股","1e3 元／股","1 元／千股",True,None):
            self.assertIsNone(v.parse_amount(raw,("元/股",)))
    def test_mixed_reference(self):
        x=v.candidate(raw(),A,source())
        self.assertEqual(x["cash_per_share_candidate"],"1")
        self.assertEqual(x["bonus_shares_per_1000_candidate"],"100")
        self.assertTrue(x["simple_economics_candidate"])
        self.assertEqual(x["simple_reference_arithmetic"],"EXACT")
        self.assertFalse(x["response_date_verified"])
        self.assertFalse(x["model_admitted"])
    def test_cash_only(self):
        x=v.candidate(raw(B,cash="2 元／股",bonus="0 股"),B,source())
        self.assertEqual(x["cash_only_reference_arithmetic"],"EXACT")
        self.assertEqual(x["simple_reference_arithmetic"],"EXACT")
    def test_rights_only(self):
        x=v.candidate(raw(C,cash="0 元／股",bonus="100 股"),C,source("11","10"))
        self.assertTrue(x["simple_economics_candidate"])
        self.assertEqual(x["simple_reference_arithmetic"],"EXACT")
    def test_complex_and_missing(self):
        for changes in ({6:"1 股"},{5:"--"},{7:"0"},{11:"10 股"}):
            x=v.candidate(raw(changes=changes),A,source())
            self.assertFalse(x["simple_economics_candidate"])
            self.assertEqual(x["simple_reference_arithmetic"],"NOT_EVALUATED")
    def test_kind_mismatch(self):
        x=v.candidate(raw(B),B,source())
        self.assertFalse(x["simple_economics_candidate"])
        self.assertEqual(x["simple_reference_arithmetic"],"NOT_EVALUATED")
    def test_reference_sensitivity(self):
        x=v.candidate(raw(),A,source("12.005","10"))
        self.assertEqual(x["simple_reference_arithmetic"],"WITHIN_HALF_CENT")
        x=v.candidate(raw(),A,source("12.02","10"))
        self.assertEqual(x["simple_reference_arithmetic"],"DIFFERS")
    def test_schema_and_identity(self):
        with self.assertRaisesRegex(ValueError,"ISSUER"):
            v.candidate(raw(changes={0:"2330"}),A,source())
        obj=json.loads(raw());obj["fields"].append("最近一次申報每股盈餘")
        with self.assertRaisesRegex(ValueError,"DETAIL_FIELDS"):
            v.candidate(json.dumps(obj).encode(),A,source())
    def test_parent_pin(self):
        self.assertRegex(v.PARENT_SHA,r"^[a-f0-9]{64}$")
        with patch.object(v.p,"read_bounded",return_value=b"{}"),self.assertRaisesRegex(ValueError,"V108H_PARENT_SHA"):
            v.parent_gate(Path("."))

if __name__=="__main__":unittest.main()
