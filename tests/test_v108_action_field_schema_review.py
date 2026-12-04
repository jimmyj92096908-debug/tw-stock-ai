import unittest
from datetime import date
import json
from unittest.mock import patch
from scripts import v108_action_field_schema_review as v

LO=date(2022,1,1);HI=date(2022,12,31)
A=("twse","2330","2022-02-07","CAPITAL_REDUCTION")
B=("twse","2331","2022-05-03","CAPITAL_REDUCTION")

def row(code="2330",day="111/02/07"):
    return [day,code,"測試","100","120","132","108","120","--","退還股款","detail"]

def raw(rows,wrapped=False,fields=None):
    t={"fields":list(v.FIELDS) if fields is None else fields,"data":rows}
    o={"stat":"OK",**({"tables":[t]} if wrapped else t)}
    return json.dumps(o,ensure_ascii=False).encode()

class FieldReview(unittest.TestCase):
    def test_exact_field_rows(self):
        for wrapped in (False,True):
            a,b=v.annual_rows(raw([row()],wrapped),LO,HI,{A})
            self.assertEqual(a[A]["停止買賣前收盤價格"],"100")
            self.assertEqual(a[A]["詳細資料"],"detail")
            self.assertEqual(b,[])
    def test_excluded_rows_retained(self):
        a,b=v.annual_rows(raw([row(),row("1589"),row("1808")]),LO,HI,{A})
        self.assertEqual(len(a),1)
        self.assertEqual(len(b),2)
    def test_schema_drift(self):
        with self.assertRaisesRegex(ValueError,"ANNUAL_SCHEMA"):
            v.annual_rows(raw([row()],fields=list(reversed(v.FIELDS))),LO,HI,{A})
    def test_missing_and_duplicate(self):
        with self.assertRaisesRegex(ValueError,"ANNUAL_IDENTITY_PARITY"):
            v.annual_rows(raw([row()]),LO,HI,{A,B})
        with self.assertRaisesRegex(ValueError,"DUPLICATE_IDENTITY"):
            v.annual_rows(raw([row(),row()]),LO,HI,{A})
    def test_scope(self):
        with self.assertRaisesRegex(ValueError,"ANNUAL_SCOPE"):
            v.annual_rows(raw([row(day="112/02/07")]),LO,HI,{A})
    def test_raw_variants_and_fields(self):
        i=v.Inventory({A,B})
        i.add(A,{"價格":"100","詳細資料":"--"})
        i.add(A,{"價格":"100.0","詳細資料":"link"})
        r=i.result()
        self.assertEqual(r["observed_identities"],1)
        self.assertEqual(r["missing_identities"],1)
        self.assertEqual(r["raw_row_variant_identities"],1)
        self.assertEqual(r["field_observation_counts"]["twse/CAPITAL_REDUCTION"]["詳細資料"],{"MISSING":1,"OTHER":1})
    def test_duplicate_and_outside(self):
        i=v.Inventory({A})
        i.add(A,{"價格":"100"});i.add(A,{"價格":"100"});i.add(B,{"價格":"100"})
        r=i.result()
        self.assertEqual(r["raw_row_variant_identities"],0)
        self.assertEqual(r["outside_frozen_union"],{"twse/CAPITAL_REDUCTION":1})
    def test_value_kind(self):
        self.assertEqual([v.value_kind(x) for x in ("",None,"--","0","2.50","未定",True)],
                         ["MISSING","MISSING","MISSING","NUMERIC_TEXT","NUMERIC_TEXT","OTHER","OTHER"])
    def test_parent_tamper(self):
        from pathlib import Path
        with patch.object(v.p,"read_bounded",return_value=b"{}"),self.assertRaisesRegex(ValueError,"V108B_PARENT_SHA"):
            v.parent_gate(Path("."))

if __name__=="__main__":unittest.main()
