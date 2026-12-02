import json
import unittest
from scripts.v80_credit_source_candidates import integer,day,ratio,candidate,parse,alias,TW_FIELDS

def twrow(s="2330",mb="110",sb="20",ml="200",sl="100",mp="100",sp="25"):
    return [s,"測試","10","0","0",mp,mb,ml,"0","0","5",sp,sb,sl,"0",""]

def twbody(rows=None,fields=None):
    rows=[twrow()] if rows is None else rows
    fields=list(TW_FIELDS)+["資券互抵","註記"] if fields is None else fields
    return json.dumps({"stat":"OK","date":"20261202","tables":[{"fields":fields,
        "data":rows+[twrow("ETF"+str(i)) for i in range(100)]}]}).encode()

def tprow(s="8937",d="1151202"):
    return {"Date":d,"SecuritiesCompanyCode":s,"MarginPurchaseBalance":"100",
            "ShortSaleBalance":"10","MarginPurchaseLimit":"200","ShortSaleLimit":"50"}

def tpbody(rows=None):
    return json.dumps((rows if rows is not None else [tprow()])+[tprow("ETF"+str(i)) for i in range(100)]).encode()

class CreditCandidates(unittest.TestCase):
    def test_integer_missing(self):
        for v in (None,"","--","-","—"):
            self.assertIsNone(integer(v))
        self.assertEqual(integer("0"),0)
        self.assertEqual(integer("12,345"),12345)
    def test_invalid_numeric(self):
        for v in (True,1.5,"1,2","-1","NaN","1e3",10**15):
            with self.assertRaises(ValueError):
                integer(v)
    def test_dates(self):
        for v in ("20261202","1151202","2026-12-02"):
            self.assertEqual(day(v),"2026-12-02")
        for v in ("20261201","1151203",None):
            with self.assertRaises(ValueError):
                day(v)
    def test_ratio_zero(self):
        self.assertIsNone(ratio(10,0))
        self.assertIsNone(ratio(None,10))
        self.assertEqual(ratio(0,10),"0.00000000")
        self.assertEqual(ratio(8,10,True),"-0.20000000")
    def test_ratio_canonical_small_values(self):
        self.assertEqual(ratio(1,10**8),"0.00000001")
        self.assertEqual(ratio(1,10**9),"0.00000000")
        self.assertEqual(ratio(10**9-1,10**9,True),"0.00000000")
        self.assertEqual(ratio(10**8-1,10**8,True),"-0.00000001")
        self.assertEqual(ratio(100,100,True),"0.00000000")
        self.assertEqual(ratio(1,3),"0.33333333")
        self.assertEqual(ratio(10,1),"10.00000000")
    def test_twse(self):
        a,m=parse("twse",twbody(),{"2330":"twse","2317":"twse","8937":"tpex"})
        self.assertEqual(a[0]["values"],["0.55000000","0.20000000","0.18181818","0.10000000","-0.20000000"])
        self.assertEqual(m["blocked_counts"]["NO_SOURCE_ROW"],1)
    def test_twse_drift(self):
        fields=list(TW_FIELDS)+["資券互抵","註記"]
        fields[6]="未知欄位"
        with self.assertRaisesRegex(ValueError,"TWSE_SCHEMA"):
            parse("twse",twbody(fields=fields),{"2330":"twse"})
    def test_twse_duplicate(self):
        with self.assertRaisesRegex(ValueError,"CREDIT_DUPLICATE"):
            parse("twse",twbody([twrow(),twrow()]),{"2330":"twse"})
    def test_invalid_quarantined(self):
        a,m=parse("twse",twbody([twrow(mb="unknown")]),{"2330":"twse"})
        self.assertEqual(a,[])
        self.assertEqual(m["blocked_counts"]["CREDIT_NUMERIC"],1)
    def test_tpex(self):
        a,m=parse("tpex",tpbody(),{"8937":"tpex"})
        self.assertEqual(a[0]["values"],["0.50000000","0.20000000","0.10000000",None,None])
    def test_tpex_mixed_dates(self):
        with self.assertRaisesRegex(ValueError,"CREDIT_DATE"):
            parse("tpex",tpbody([tprow(d="1151201")]),{"8937":"tpex"})
    def test_alias_conflict(self):
        with self.assertRaisesRegex(ValueError,"CREDIT_ALIAS_CONFLICT"):
            alias({"a":"10","b":"11"},("a","b"))
    def test_absent_quota_not_zero(self):
        a=tprow()
        del a["MarginPurchaseLimit"],a["ShortSaleLimit"]
        rows,m=parse("tpex",tpbody([a]),{"8937":"tpex"})
        self.assertEqual(rows[0]["values"],[None,None,"0.10000000",None,None])
    def test_no_factor(self):
        a,m=parse("twse",twbody([twrow(mb="-",sb="-",ml="0",sl="0",mp="-",sp="-")]),{"2330":"twse"})
        self.assertEqual(a,[])
        self.assertEqual(m["blocked_counts"]["NO_NUMERIC_FACTOR"],1)

if __name__=="__main__":
    unittest.main()
