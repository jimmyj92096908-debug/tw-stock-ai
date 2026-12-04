import json
import unittest
from datetime import date,timedelta
from pathlib import Path
from unittest.mock import patch
from scripts import v109_taiex_breadth_integration as v

def sample(fields=None,rows=None):
    fields=fields or ["日期",v.FIELD,v.AMOUNT]
    rows=rows if rows is not None else [["113/06/03","21,000.50","100,000"]]
    raw=json.dumps({"stat":"OK","fields":fields,"data":rows},ensure_ascii=False).encode()
    return raw,{"sha256":v.p.sha(raw)}

class IndexIntegration(unittest.TestCase):
    def test_pin(self):
        self.assertRegex(v.PARENT_SHA,r"^[a-f0-9]{64}$")
        with patch.object(v.p,"read_bounded",return_value=b"{}"),self.assertRaisesRegex(ValueError,"V109B_PARENT_SHA"):
            v.gate(Path("."))
    def test_parse(self):
        raw,rec=sample()
        self.assertEqual(v.parse(raw,rec,"2024-06"),{"2024-06-03":(v.D("21000.50"),v.D("100000"))})
    def test_receipt_mismatch(self):
        raw,rec=sample()
        with self.assertRaisesRegex(ValueError,"RECEIPT_HASH"):
            v.parse(raw,{"sha256":"0"*64},"2024-06")
    def test_wrong_month(self):
        raw,rec=sample()
        with self.assertRaisesRegex(ValueError,"CALENDAR_MONTH"):
            v.parse(raw,rec,"2024-07")
    def test_schema(self):
        raw,rec=sample(["日期","其他",v.AMOUNT])
        with self.assertRaisesRegex(ValueError,"INDEX_SCHEMA"):
            v.parse(raw,rec,"2024-06")
    def test_number(self):
        for x in ("NaN","1,23","-1","1e3",1,None):
            with self.assertRaisesRegex(ValueError,"INDEX_NUMBER"):v.numeric(x)
    def test_value(self):
        for price,amount in (("0","100"),("100","0.5")):
            raw,rec=sample(rows=[["113/06/03",price,amount]])
            with self.assertRaisesRegex(ValueError,"INDEX_VALUE"):
                v.parse(raw,rec,"2024-06")
    def test_merge(self):
        old={"a":(1,2)};new={**old,"b":(2,3)}
        self.assertEqual(v.merge(old,new),new)
        self.assertEqual(v.merge(None,new),new)
        with self.assertRaisesRegex(ValueError,"SUPPLEMENT_LOSES_DATES"):v.merge(old,{"b":(2,3)})
        with self.assertRaisesRegex(ValueError,"INDEX_REVISION_REVIEW"):v.merge(old,{"a":(1,3)})
    def test_metrics_and_warmup(self):
        seq=[(v.D(j),v.D(100)) for j in range(1,122)]
        self.assertEqual(v.state(v.metrics(seq[:60])),"INSUFFICIENT")
        x=v.metrics(seq)
        self.assertEqual(v.state(x),"INDEX_ABOVE_BOTH")
        self.assertEqual(x["windows"]["120"]["return_percent"],12000)
        self.assertEqual(x["turnover_ratio_prior20"],1)
    def test_turnover_excludes_current(self):
        seq=[(v.D(100),v.D(100))]*20+[(v.D(100),v.D(200))]
        self.assertEqual(v.metrics(seq)["turnover_ratio_prior20"],2)
    def test_comparisons(self):
        cases=(("INDEX_ABOVE_BOTH","BROAD_STRENGTH","ALIGNED_STRENGTH"),
            ("INDEX_BELOW_BOTH","BROAD_WEAKNESS","ALIGNED_WEAKNESS"),
            ("INDEX_ABOVE_BOTH","BROAD_WEAKNESS","INDEX_STRONG_BREADTH_WEAK"),
            ("INDEX_BELOW_BOTH","BROAD_STRENGTH","INDEX_WEAK_BREADTH_STRONG"),
            ("INSUFFICIENT","BROAD_STRENGTH","INSUFFICIENT"),
            ("INDEX_MIXED","BROAD_STRENGTH","MIXED"))
        for a,b,c in cases:self.assertEqual(v.compare(a,b),c)
    def test_prefix_no_future(self):
        cal=[(date(2024,1,1)+timedelta(days=j)).isoformat() for j in range(65)]
        idx={d:(v.D(j+1),v.D(100)) for j,d in enumerate(cal)}
        rows=[{"market":"twse","date":d,"variants":{k:{"state":"BROAD_WEAKNESS","model_admitted":False} for k in v.b.VARIANTS}} for d in cal]
        x=v.integrate(cal,idx,rows)
        self.assertEqual(x[:61],v.integrate(cal[:61],idx,rows[:61]))
        self.assertEqual(x[-1]["variants"]["raw"]["comparison"],"INDEX_STRONG_BREADTH_WEAK")
        self.assertFalse(x[-1]["model_admitted"])
        with self.assertRaisesRegex(ValueError,"BREADTH_SESSION_PARITY"):
            v.integrate(cal,idx,[{**rows[0],"market":"tpex"},*rows[1:]])

if __name__=="__main__":unittest.main()
