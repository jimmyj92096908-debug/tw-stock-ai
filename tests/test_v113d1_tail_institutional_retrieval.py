from datetime import date,timedelta,datetime,timezone
import hashlib
import json
from pathlib import Path
import tempfile
import unittest
from scripts import v113d1_tail_institutional_retrieval as t

TEMPLATE=({"response":"json"},"iso")
def fixture():
    days=[date(2026,11,27)]
    while len(days)<1216:
        q=days[-1]-timedelta(days=1)
        while q.weekday()>=5:q-=timedelta(days=1)
        days.append(q)
    cal=[q.isoformat() for q in reversed(days)]
    parent={"status":"V113D_TAIL_COVERAGE_AUDIT_COMPLETE","baseline_feature_sha256":t.d.c.FEATURE_SHA,
        "historical_research_rows":t.d.c.TOTAL,"calendar_cutoff":cal[-1],
        "latest_common_feature_date":"2026-11-20","missing_cache_dates_union":{m:list(t.DATES) for m in t.r.URLS},
        "model_release":"BLOCKED","trade_authorized":False,"incremental_source_retrieval_executed":False,
        "actual_predictions_issued":0,"latest":{m:{"latest_institutional_cache_date":"2026-11-19",
        "missing_cache_dates_for_cutoff":list(t.DATES),"cutoff_rows":{"technical_rows":n,"joined_feature_rows":0}}
        for m,n in (("twse",932),("tpex",583))}}
    return parent,cal

class TailCapture(unittest.TestCase):
    def test_pinned_scope_and_changed_dates(self):
        parent,cal=fixture()
        t.validate_parent(parent,cal)
        parent["missing_cache_dates_union"]["twse"].pop()
        with self.assertRaises(ValueError):t.validate_parent(parent,cal)
        parent,cal=fixture();parent["model_release"]="PASS"
        with self.assertRaises(ValueError):t.validate_parent(parent,cal)

    def test_complete_receipts_and_budget(self):
        with tempfile.TemporaryDirectory() as tmp:
            dest=Path(tmp)/"new";calls=[];pauses=[]
            def fetch(m,params):
                calls.append((m,params))
                return b'{"synthetic":true}'
            q=t.retrieve(dest,TEMPLATE,fetcher=fetch,inspector=lambda *_:{"ARITHMETIC_MATCH":600},pause=pauses.append)
            self.assertEqual(q["status"],"V113D1_TAIL_CAPTURE_COMPLETE")
            self.assertEqual(q["verified_market_days"],10)
            self.assertEqual(calls,[(m,t.r.parameters(m,d,TEMPLATE)) for m,d in t.PLAN])
            self.assertEqual(pauses,[20]*9)
            self.assertEqual(q["arithmetic_rows_by_market"],{"twse":3000,"tpex":3000})
            self.assertEqual(json.loads((dest/"report.json").read_bytes()),q)
            for e in q["entries"]:
                stem=e["market"]+"-"+e["date"]
                raw=(dest/(stem+".response.json")).read_bytes()
                receipt=json.loads((dest/(stem+".receipt.json")).read_bytes())
                self.assertEqual(hashlib.sha256(raw).hexdigest(),receipt["response_sha256"])
                self.assertEqual(receipt,{k:v for k,v in e.items() if k not in ("status","counts")})
            self.assertFalse(q["historical_publication_time_verified"])
            self.assertEqual(q["model_release"],"BLOCKED")
            with self.assertRaises(FileExistsError):t.retrieve(dest,TEMPLATE,fetcher=fetch,pause=pauses.append)
            self.assertEqual(len(calls),10)

    def test_transport_failure_stops_and_preserves_prior(self):
        with tempfile.TemporaryDirectory() as tmp:
            dest=Path(tmp)/"new";calls=[]
            def fetch(m,params):
                calls.append(m)
                if len(calls)==2:raise TimeoutError("private diagnostic")
                return b"{}"
            q=t.retrieve(dest,TEMPLATE,fetcher=fetch,inspector=lambda *_:{"ARITHMETIC_MATCH":600},pause=lambda _:None)
            self.assertEqual(q["status"],"V113D1_TAIL_CAPTURE_PARTIAL")
            self.assertEqual(q["verified_market_days"],1)
            self.assertEqual(q["http_request_attempts"],2)
            self.assertEqual(q["automatic_retries"],0)
            self.assertTrue((dest/"twse-2026-11-20.response.json").is_file())
            self.assertNotIn("private diagnostic",json.dumps(q))

    def test_small_or_invalid_body_not_admitted(self):
        for raw,count in ((b"{}",499),(b"",600)):
            with tempfile.TemporaryDirectory() as tmp:
                q=t.retrieve(Path(tmp)/"new",TEMPLATE,fetcher=lambda *_:raw,
                    inspector=lambda *_:{"ARITHMETIC_MATCH":count},pause=lambda _:None)
                self.assertEqual(q["http_request_attempts"],1)
                self.assertEqual(q["verified_market_days"],0)
                self.assertFalse(q["incremental_factors_recomputed"])
                for k in ("approved_training_rows","actual_predictions_issued","production_neon_writes",
                    "line_messages_sent","orders_submitted"):self.assertEqual(q[k],0)

    def test_real_inspector_rejects_invalid_schema(self):
        with tempfile.TemporaryDirectory() as tmp:
            q=t.retrieve(Path(tmp)/"new",TEMPLATE,fetcher=lambda *_:b'{"date":"20261120","stat":"OK","data":[]}',
                pause=lambda _:None)
            self.assertEqual(q["verified_market_days"],0)
            self.assertEqual(q["http_request_attempts"],1)
            self.assertEqual(q["entries"][0]["status"],"blocked")

if __name__=="__main__":unittest.main()
