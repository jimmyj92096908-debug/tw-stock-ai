import hashlib
import json
import tempfile
import unittest
from pathlib import Path
from scripts import v84_twse_credit_sbl_history_pilot as v84
from scripts.v85_credit_continuity_diagnostics import (
    endpoint,short_cross,transitions,summarize_issues,replay_batch,EXPECTED)
from tests.test_v80_credit_source_candidates import twrow,twbody
from tests.test_v81_sbl_source_candidates import row

D,E=v84.DATES[:2]
R={"2330":"twse","2317":"twse","8937":"tpex"}

def credit(s,d,mp=100,mb=110,sp=25,sb=20):
    return {"market":"twse","stock_id":s,"report_date":d,
            "previous_margin":mp,"current_margin":mb,"previous_short":sp,"current_short":sb}

class ContinuityDiagnostics(unittest.TestCase):
    def test_endpoint_states(self):
        self.assertEqual(endpoint(None,None,"x")["state"],"NO_SOURCE_ROW")
        self.assertEqual(endpoint(None,["x"],"x")["state"],"ROW_QUARANTINED")
        self.assertEqual(endpoint({},["x"],"x")["state"],"MISSING_VALUE")
        self.assertEqual(endpoint({"x":0},["x"],"x")["state"],"NUMERIC")
    def test_short_cross(self):
        a=row()
        a[6]="20,000"
        self.assertEqual(short_cross(20,a,6),"SBL_1000_TIMES_CREDIT")
        self.assertEqual(short_cross(19,a,6),"OTHER_DIFFERENCE")
        a[6]="0"
        self.assertEqual(short_cross(0,a,6),"BOTH_ZERO")
        self.assertEqual(short_cross(None,a,6),"MISSING_ENDPOINT")
        a[6]="bad"
        self.assertEqual(short_cross(20,a,6),"INVALID_SBL_VALUE")
    def test_matched_zero(self):
        a=credit("2330",D,mb=0,sb=0)
        b=credit("2330",E,mp=0,sp=0)
        issues,c=transitions(D,E,"credit",[a],[b],{"2330":[]},{"2330":[]},{"2330":"twse"})
        self.assertEqual(issues,[])
        self.assertEqual(c,{"current_margin":{"MATCH":1},"current_short":{"MATCH":1}})
    def test_two_differences(self):
        a=credit("2330",D)
        b=credit("2330",E,mp=111,sp=19)
        p,q=row(),row()
        p[6]="20000"
        q[2]="19000"
        issues,c=transitions(D,E,"credit",[a],[b],{"2330":twrow()},{"2330":twrow()},
                            {"2330":"twse"},({"2330":p},{"2330":q}))
        self.assertEqual([x["delta_new_previous_minus_old_current"] for x in issues],[1,-1])
        self.assertTrue(all(x["cause"]=="UNRESOLVED" and not x["cause_verified"] for x in issues))
        self.assertEqual(issues[1]["same_date_short_crosscheck"],
                         {"old_current":"SBL_1000_TIMES_CREDIT","new_previous":"SBL_1000_TIMES_CREDIT"})
        masks,summary=summarize_issues(issues)
        self.assertEqual(len(masks),2)
        self.assertEqual(summary["distinct_differing_stocks"],1)
        self.assertEqual(summary["delta_sign_counts"],{"POSITIVE":1,"NEGATIVE":1})
        self.assertTrue(all(len(x["reasons"])==2 for x in masks))
    def test_missing_state_not_zero(self):
        a=credit("2330",D)
        issues,c=transitions(D,E,"credit",[a],[],{"2330":twrow()},{"2330":twrow()},R)
        self.assertEqual(len(issues),4)
        self.assertEqual(c["current_margin"],{"MISSING_ENDPOINT":2})
        self.assertEqual(issues[1]["new_previous"]["state"],"ROW_QUARANTINED")
        self.assertTrue(all(x["delta_new_previous_minus_old_current"] is None for x in issues))
    def test_sbl(self):
        a={"market":"twse","stock_id":"2330","report_date":D,"balance":10}
        b={"market":"twse","stock_id":"2330","report_date":E,"previous":10}
        issues,c=transitions(D,E,"sbl",[a],[b],{"2330":[]},{"2330":[]},R)
        self.assertEqual(c,{"balance":{"MISSING_ENDPOINT":1,"MATCH":1}})
        self.assertEqual(issues[0]["stock_id"],"2317")
    def test_duplicate(self):
        a=credit("2330",D)
        with self.assertRaisesRegex(ValueError,"DUPLICATE_IDENTITY"):
            transitions(D,E,"credit",[a,a],[],{"2330":[]},{},R)
    def test_wrong_date(self):
        a=credit("2330",E)
        with self.assertRaisesRegex(ValueError,"ENDPOINT_IDENTITY"):
            transitions(D,E,"credit",[a],[],{"2330":[]},{},R)
    def test_unbound_source(self):
        with self.assertRaisesRegex(ValueError,"ENDPOINT_SOURCE"):
            transitions(D,E,"credit",[credit("2330",D)],[],{},{},R)
    def test_mask_deduplicates_adjacent(self):
        a=credit("2330",D)
        b=credit("2330",E,mp=111)
        f=v84.DATES[2]
        c=credit("2330",f,mp=112)
        r={"2330":"twse"}
        x,_=transitions(D,E,"credit",[a],[b],{"2330":[]},{"2330":[]},r)
        y,_=transitions(E,f,"credit",[b],[c],{"2330":[]},{"2330":[]},r)
        masks,_=summarize_issues(x+y)
        self.assertEqual(len(masks),3)
    def fixture(self,folder):
        data=json.loads(twbody())
        data["date"]=D.replace("-","")
        raw=json.dumps(data).encode()
        rows,stats=v84.parse("credit",raw,D,R)
        url,params=v84.job("credit",D)
        receipt={"date":D,"kind":"credit","url":url,"params":params,"status":"PARSED",
                 "captured_at_utc":"2026-12-02T21:03:23+00:00",
                 "bytes":len(raw),"sha256":hashlib.sha256(raw).hexdigest(),**stats}
        batch={"date":D,"kind":"credit","rows":rows}
        (folder/(D+"-credit.json")).write_bytes(raw)
        (folder/(D+"-credit.receipt.json")).write_text(json.dumps(receipt),encoding="utf-8")
        return receipt,batch
    def test_replay(self):
        with tempfile.TemporaryDirectory() as p:
            folder=Path(p)
            receipt,batch=self.fixture(folder)
            rows,source=replay_batch(folder,receipt,batch,R)
            self.assertEqual(rows,batch["rows"])
            self.assertEqual(set(source),{"2330"})
    def test_raw_drift(self):
        with tempfile.TemporaryDirectory() as p:
            folder=Path(p)
            receipt,batch=self.fixture(folder)
            (folder/(D+"-credit.json")).write_bytes(b"{}")
            with self.assertRaisesRegex(ValueError,"RAW_PIN"):
                replay_batch(folder,receipt,batch,R)
    def test_receipt_drift(self):
        with tempfile.TemporaryDirectory() as p:
            folder=Path(p)
            receipt,batch=self.fixture(folder)
            (folder/(D+"-credit.receipt.json")).write_text("{}",encoding="utf-8")
            with self.assertRaisesRegex(ValueError,"RECEIPT_PARITY"):
                replay_batch(folder,receipt,batch,R)
    def test_batch_drift(self):
        with tempfile.TemporaryDirectory() as p:
            folder=Path(p)
            receipt,batch=self.fixture(folder)
            batch["rows"]=[]
            with self.assertRaisesRegex(ValueError,"PARSE_PARITY"):
                replay_batch(folder,receipt,batch,R)
    def test_expected_conservation(self):
        self.assertEqual(sum(sum(x.values()) for x in EXPECTED.values()),10812)
        self.assertEqual(sum(x.get("DIFFERENT",0) for x in EXPECTED.values()),38)
        self.assertEqual(sum(x["MISSING_ENDPOINT"] for x in EXPECTED.values()),44)

if __name__=="__main__":
    unittest.main()
