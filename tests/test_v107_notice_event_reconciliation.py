import json
import unittest
from scripts import v107_notice_event_reconciliation as v

def source(month):
    return {"job":month+"-twse-disposition","sha256":"a"*64,"captured_at_utc":"2026-12-04T05:00:00+00:00"}

def parent():
    return {"status":"V107D_BATCH_COMPLETE","parsed_source_month_jobs":244,"total_source_month_jobs":244,
        "all_four_parsed_months":61,"parsed_months_by_source":{m+"/"+k:61 for m,k in v.p.URLS},
        "recovered_source_month_jobs":2,"quarantined_source_month_jobs":0,"blocked":[],
        "store_bytes":v.OWNER_BYTES,"model_release":"BLOCKED","approved_training_rows":0,
        "production_neon_writes":0,"line_messages_sent":0}

class Reconciliation(unittest.TestCase):
    def test_parent_gate(self):
        v.check_parent(parent())
        for k,x in (("parsed_source_month_jobs",243),("store_bytes",0),("approved_training_rows",1),("model_release","PASS")):
            with self.subTest(k=k),self.assertRaisesRegex(ValueError,"PARENT_GATE"):
                v.check_parent(parent()|{k:x})
    def test_exact_repeat(self):
        l=v.Ledger();key=("twse","disposition","2330","2024-06-28")
        for m in ("2024-06","2024-07"):
            l.add(key,{"scheduled_end":"2024-07-12"},source(m),0,"b"*64,True)
        a=l.summary()["twse/disposition"]
        self.assertEqual((a["distinct_identity_groups"],a["exact_payload_repeat_observations"]),(1,1))
        record=next(l.records())
        self.assertEqual(len(record["variants"][0]["observations"]),2)
        self.assertIsNone(record["historical_available_at"])
        self.assertFalse(record["model_admitted"])
    def test_different_versions_retained(self):
        l=v.Ledger();key=("twse","disposition","2330","2024-06-28")
        for m,end in (("2024-06","2024-07-12"),("2024-07","2024-07-15")):
            l.add(key,{"scheduled_end":end},source(m),0,"b"*64,True)
        a=next(l.records())
        self.assertEqual(a["status"],"MULTIPLE_VARIANTS_REVIEW")
        self.assertEqual(len(a["variants"]),2)
        self.assertEqual(l.summary()["twse/disposition"]["exact_payload_repeat_observations"],0)
    def test_distinct_markets_and_dates(self):
        l=v.Ledger()
        for i,(m,k,d) in enumerate((("twse","attention","2024-06-28"),("tpex","attention","2024-06-28"),("twse","disposition","2024-06-28"),("twse","attention","2024-06-27"))):
            l.add((m,k,"2330",d),{},source("2024-06"),i,"b"*64,True)
        self.assertEqual(len(list(l.records())),4)
    def test_excluded_codes(self):
        l=v.Ledger()
        for i,s in enumerate(("1589","1808","00679B","2330")):
            l.add(("twse","attention",s,"2024-06-28"),{},source("2024-06"),i,"b"*64,v.eligible(s))
        a=l.summary()["twse/attention"]
        self.assertEqual(a["excluded_code_observations"],3)
        self.assertEqual(a["eligible_code_observations"],1)
        self.assertEqual(next(l.records())["stock_id"],"2330")
    def test_duplicate_source_row(self):
        l=v.Ledger();args=(("twse","attention","2330","2024-06-28"),{},source("2024-06"),0,"b"*64,True)
        l.add(*args)
        with self.assertRaisesRegex(ValueError,"DUPLICATE_SOURCE_ROW"):l.add(*args)
    def test_canonical_dict_order(self):
        self.assertEqual(v.digest({"b":1,"a":2}),v.digest({"a":2,"b":1}))
    def test_tw_attention_candidate(self):
        row=[1,"2330","台積電",1,"測試","113.06.28","100","20"]
        raw=v.canonical({"stat":"OK","fields":list(v.TW_FIELDS),"data":[row]})
        s=v.hist.parse("twse","attention","2024-06",raw,v.TW_FIELDS)
        a=list(v.candidates("twse","attention","2024-06",raw,s))
        self.assertEqual(a[0][0],("twse","attention","2330","2024-06-28"))
        self.assertEqual(a[0][1]["reason"],"測試")
        self.assertEqual(a[0][3],v.digest(row))
    def test_disposition_carry_in_and_placeholder(self):
        row=[1,"113/06/28","3362","先進光",1,"113/07/01~113/07/12","原因","第一次處置","約每5分鐘撮合一次","100","20","link"]
        empty=[2,"113/07/02",""," "*16,"","","","","本日無處置資料","","",""]
        raw=v.canonical({"stat":"ok","date":"20240701~20240731","tables":[{"title":"上櫃處置有價證券","fields":list(v.semantic.TP),"data":[row,empty]}]})
        s=v.hist.parse("tpex","disposition","2024-07",raw,())
        a=list(v.candidates("tpex","disposition","2024-07",raw,s))
        self.assertEqual(len(a),1)
        self.assertEqual(a[0][0][-1],"2024-06-28")
        self.assertEqual(a[0][1]["matching_minutes_candidate"],5)
        self.assertEqual(s["no_new_notice_placeholder_dates"],["2024-07-02"])
    def test_receipt_row_mismatch(self):
        raw=v.canonical({"stat":"OK","fields":list(v.TW_FIELDS),"data":[]})
        with self.assertRaisesRegex(ValueError,"ATTENTION_ROW_PARITY"):
            list(v.candidates("twse","attention","2024-06",raw,{"source_rows":1}))

if __name__=="__main__":unittest.main()
