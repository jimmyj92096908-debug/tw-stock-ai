import json
import unittest
from scripts.v87_tpex_history_semantic_replay import (
    CREDIT_FIELDS,SBL_FIELDS,table,credit_row,parse,compare,numeric)
from scripts.v86_tpex_history_source_pilot import DATES

D=DATES[1]
R={"8937":"tpex","3290":"tpex","2330":"twse"}

def cr(s="8937"):
    return [s,"測試","90","12","2","0","100","0","50","200","8","5","2","1","10","0","20","50","0",""]

def sr(s="8937"):
    return [s,"測試","8000","5000","2000","1000","10000","50000","100000","20000","5000","-2000","113000","50000",""]

def body(kind,rows=None,d=D,fields=None,stat="ok"):
    f=CREDIT_FIELDS if kind=="credit" else SBL_FIELDS
    fn=cr if kind=="credit" else sr
    return json.dumps({"stat":stat,"date":d.replace("-",""),"tables":[
        {"date":d,"fields":list(fields if fields is not None else f),
         "data":(rows if rows is not None else [fn()])+[fn("ETF"+str(i)) for i in range(100)]}]}).encode()

class TpexSemanticReplay(unittest.TestCase):
    def test_credit_values(self):
        a,m=parse(body("credit"),D,"credit",R)
        self.assertEqual(a[0]["values"],["0.50000000","0.20000000","0.10000000","0.11111111","0.25000000"])
        self.assertEqual(a[0]["report_date"],D)
        self.assertEqual(m["blocked"],{"NO_SOURCE_ROW":1})
    def test_sbl_values(self):
        a,m=parse(body("sbl"),D,"sbl",R)
        self.assertEqual(a[0]["market"],"tpex")
        self.assertEqual(a[0]["report_date"],D)
        self.assertEqual(a[0]["values"],["0.13000000","0.20000000","0.05000000","0.91869919"])
    def test_exact_header(self):
        f=list(CREDIT_FIELDS)
        f[2],f[10]=f[10],f[2]
        with self.assertRaisesRegex(ValueError,"EXACT_HEADER"):
            table(body("credit",fields=f),D,"credit")
    def test_date(self):
        with self.assertRaisesRegex(ValueError,"SOURCE_DATE_MISMATCH"):
            table(body("credit",d=DATES[0]),D,"credit")
    def test_status(self):
        with self.assertRaisesRegex(ValueError,"SOURCE_STATUS"):
            table(body("credit",stat="error"),D,"credit")
    def test_duplicate(self):
        with self.assertRaisesRegex(ValueError,"DUPLICATE_OR_EXCLUDED"):
            parse(body("credit",[cr(),cr()]),D,"credit",R)
    def test_credit_arithmetic(self):
        r=cr()
        r[3]="999"
        a=credit_row(r,D)
        self.assertEqual(a["margin_arithmetic"],"UNRECONCILED")
        self.assertIsNone(a["values"][3])
    def test_sbl_arithmetic(self):
        r=sr()
        r[12]="114000"
        a,m=parse(body("sbl",[r]),D,"sbl",R)
        self.assertEqual(a,[])
        self.assertEqual(m["blocked"]["SBL_BALANCE_RECONCILIATION"],1)
    def test_missing_and_zero(self):
        r=cr()
        r[2]="-"
        r[9]="0"
        a=credit_row(r,D)
        self.assertIsNone(a["values"][0])
        self.assertIsNone(a["values"][3])
    def test_numeric_quarantine(self):
        r=cr()
        r[6]="bad"
        a,m=parse(body("credit",[r]),D,"credit",R)
        self.assertEqual(a,[])
        self.assertEqual(m["blocked"]["CREDIT_NUMERIC"],1)
    def test_parity(self):
        a=credit_row(cr(),D)
        p,issues=compare([a],[dict(a)],("values","current_margin"))
        self.assertTrue(p["exact_parity"])
        self.assertEqual(issues,[])
        p,issues=compare([a],[{**a,"current_margin":999}],("values","current_margin"))
        self.assertFalse(p["exact_parity"])
        self.assertEqual(issues[0]["fields"],["current_margin"])
    def test_identity_and_missing(self):
        a=credit_row(cr(),D)
        b=credit_row(cr("3290"),D)
        p,issues=compare([a],[b],("values",))
        self.assertEqual(p["counts"],{"OLD_ONLY":1,"NEW_ONLY":1})
        self.assertFalse(p["exact_parity"])
        self.assertEqual(numeric([a,{**b,"values":[None]*5}]),[a])

if __name__=="__main__":
    unittest.main()
