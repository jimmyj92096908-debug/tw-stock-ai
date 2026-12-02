import json
import unittest
from scripts.v81_sbl_source_candidates import signed,candidate,parse,FIELDS,PREFIXED

def row(s="2330"):
    return [s,"測試","10","0","0","0","10","100","100","20","5","-2","113","50",""]

def body(rows=None,fields=FIELDS,day="20261202"):
    return json.dumps({"stat":"OK","date":day,"fields":list(fields),
        "data":(rows if rows is not None else [row()])+[row("ETF"+str(i)) for i in range(100)]}).encode()

class LendingSale(unittest.TestCase):
    def test_signed(self):
        self.assertEqual(signed("-1,000"),-1000)
        self.assertEqual(signed(-20),-20)
        self.assertIsNone(signed("-"))
        self.assertEqual(signed("0"),0)
    def test_candidate(self):
        c=candidate(row())
        self.assertEqual(c["values"][:3],["0.13000000","0.20000000","0.05000000"])
        self.assertEqual(c["values"][3],"0.91869919")
    def test_arithmetic(self):
        a=row()
        a[12]="114"
        with self.assertRaisesRegex(ValueError,"SBL_BALANCE_RECONCILIATION"):
            candidate(a)
    def test_missing(self):
        a=row()
        a[11]="-"
        with self.assertRaisesRegex(ValueError,"SBL_MISSING_BALANCE"):
            candidate(a)
    def test_zero_previous(self):
        a=row()
        a[8:13]=["0","10","0","0","10"]
        self.assertEqual(candidate(a)["values"],[None,None,None,"0.50000000"])
    def test_missing_margin_short(self):
        a=row()
        a[6]="--"
        self.assertIsNone(candidate(a)["values"][3])
    def test_both_schemas(self):
        for f in (FIELDS,PREFIXED):
            a,m=parse(body(fields=f),{"2330":"twse","2317":"twse","8937":"tpex"})
            self.assertEqual(len(a),1)
            self.assertEqual(m["blocked_counts"]["NO_SOURCE_ROW"],1)
    def test_wrong_date(self):
        with self.assertRaisesRegex(ValueError,"SBL_DATE"):
            parse(body(day="20261201"),{"2330":"twse"})
    def test_wrong_schema(self):
        f=list(FIELDS)
        f[11]="其他"
        with self.assertRaisesRegex(ValueError,"SBL_SCHEMA"):
            parse(body(fields=f),{"2330":"twse"})
    def test_duplicate(self):
        with self.assertRaisesRegex(ValueError,"SBL_DUPLICATE"):
            parse(body([row(),row()]),{"2330":"twse"})
    def test_quarantine(self):
        a=row()
        a[12]="114"
        rows,m=parse(body([a]),{"2330":"twse"})
        self.assertEqual(rows,[])
        self.assertEqual(m["blocked_counts"]["SBL_BALANCE_RECONCILIATION"],1)

if __name__=="__main__":
    unittest.main()
