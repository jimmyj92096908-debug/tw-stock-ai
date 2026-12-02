import json
import unittest
from scripts.v84_twse_credit_sbl_history_pilot import (
    DATES,job,parse,credit_row,continuity,crosscheck)
from tests.test_v80_credit_source_candidates import twbody,twrow
from tests.test_v81_sbl_source_candidates import body,row

D=DATES[0]
R={"2330":"twse","2317":"twse","8937":"tpex"}

def dated(raw,d=D):
    obj=json.loads(raw)
    obj["date"]=d.replace("-","")
    return json.dumps(obj).encode()

class HistoryPilot(unittest.TestCase):
    def test_jobs(self):
        for k in ("credit","sbl"):
            self.assertEqual(job(k,D)[1]["date"],"20261123")
        self.assertNotEqual(job("credit",D)[0],job("sbl",D)[0])
    def test_credit(self):
        rows,m=parse("credit",dated(twbody()),D,R)
        self.assertEqual(rows[0]["report_date"],D)
        self.assertEqual(rows[0]["values"],["0.55000000","0.20000000","0.18181818","0.10000000","-0.20000000"])
        self.assertEqual(m["blocked"]["NO_SOURCE_ROW"],1)
    def test_sbl(self):
        rows,m=parse("sbl",dated(body()),D,R)
        self.assertEqual(rows[0]["report_date"],D)
        self.assertEqual(rows[0]["balance"],113)
        self.assertEqual(m["candidate_rows"],1)
    def test_date_rejected(self):
        for k,raw in (("credit",twbody()),("sbl",body())):
            with self.assertRaisesRegex(ValueError,"SOURCE_DATE"):
                parse(k,raw,D,R)
    def test_schema_rejected(self):
        obj=json.loads(dated(body()))
        obj["fields"][11]="unknown"
        with self.assertRaisesRegex(ValueError,"SBL_SCHEMA"):
            parse("sbl",json.dumps(obj).encode(),D,R)
    def test_duplicate_rejected(self):
        with self.assertRaisesRegex(ValueError,"SOURCE_IDENTITY"):
            parse("credit",dated(twbody([twrow(),twrow()])),D,R)
    def test_credit_change_block(self):
        a=twrow()
        a[2]="999"
        c=credit_row(a,D)
        self.assertIsNone(c["values"][3])
        self.assertEqual(c["margin_arithmetic"],"UNRECONCILED")
    def test_sbl_arithmetic_block(self):
        a=row()
        a[12]="114"
        rows,m=parse("sbl",dated(body([a])),D,R)
        self.assertEqual(rows,[])
        self.assertEqual(m["blocked"]["SBL_BALANCE_RECONCILIATION"],1)
    def test_credit_continuity(self):
        a=credit_row(twrow(),D)
        b={**a,"previous_margin":a["current_margin"],"previous_short":999}
        c=continuity([a],[b],"credit",R)
        self.assertEqual(c["current_margin"],{"MATCH":1,"MISSING_ENDPOINT":1})
        self.assertEqual(c["current_short"],{"DIFFERENT":1,"MISSING_ENDPOINT":1})
    def test_sbl_continuity_zero(self):
        a={"stock_id":"2330","balance":0}
        b={"stock_id":"2330","previous":0}
        self.assertEqual(continuity([a],[b],"sbl",R)["balance"],{"MATCH":1,"MISSING_ENDPOINT":1})
    def test_crosscheck(self):
        c=[{"stock_id":"2330","current_short":20},{"stock_id":"2317","current_short":0}]
        s=[{"stock_id":"2330","margin_short_balance":20000},{"stock_id":"2317","margin_short_balance":0},
           {"stock_id":"9999","margin_short_balance":1}]
        self.assertEqual(crosscheck(c,s),{"SBL_1000_TIMES_CREDIT":1,"BOTH_ZERO":1,"MISSING_ENDPOINT":1})
    def test_missing_not_zero(self):
        a=twrow(mb="-",sb="-",ml="0",sl="0",mp="-",sp="-")
        c=credit_row(a,D)
        self.assertEqual(c["values"],[None]*5)
    def test_excluded(self):
        with self.assertRaisesRegex(ValueError,"SOURCE_IDENTITY"):
            parse("credit",dated(twbody([twrow("1589")])),D,{"1589":"twse"})

if __name__=="__main__":
    unittest.main()
