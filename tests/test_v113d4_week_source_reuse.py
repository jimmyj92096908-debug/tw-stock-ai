from collections import defaultdict
from datetime import datetime,timezone
import hashlib
import tempfile
from pathlib import Path
import unittest
from scripts import v113d4_week_source_reuse as w

def fixture(key,raw=b"{}"):
    url,params=w.jobs()[key]
    return {"source":url,"params":params,"raw_sha256":hashlib.sha256(raw).hexdigest(),
        "size":len(raw),"captured_at_utc":"2026-12-05T00:00:00+00:00"}

def inspect(key,raw):
    return {"status":"ARITHMETIC_CANDIDATE" if key[2]=="institutional" else
        "PARSED_DATED_QUOTE" if key[2] in ("quote","regular","full") else "PARSED_OBSERVED_EVENTS","rows":600}

class WeekSources(unittest.TestCase):
    def test_exact_plan(self):
        plan=w.jobs()
        self.assertEqual(len(plan),45)
        self.assertEqual(len({w.signature(*v) for v in plan.values()}),45)
        self.assertEqual({k[0] for k in plan},set(w.DATES))
        for day in w.DATES:
            self.assertEqual(sum(k[0]==day for k in plan),9)

    def test_saved_receipt_reused_and_tamper_blocked(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);folder=root/"v51-fixture";folder.mkdir()
            key=next(iter(w.jobs()));raw=b"{}"
            p=folder/"sample.receipt.json"
            p.write_bytes(w.d.e.t.json_bytes(fixture(key,raw)))
            body=folder/"sample.response.json";body.write_bytes(raw)
            a,b,n,u=w.inventory(root,inspector=inspect,include_bootstrap=False)
            self.assertEqual((n,u,b[key],len(a[key])),(1,0,0,1))
            q=w.reconcile(root/"output",a,b)
            self.assertEqual(q["reused_local_receipts"],1)
            self.assertEqual(q["http_request_attempts"],0)
            self.assertEqual(q["verified_source_candidates"],1)
            body.write_bytes(b'{"changed":true}')
            a,b,_,_=w.inventory(root,inspector=inspect,include_bootstrap=False)
            self.assertEqual(b[key],1)
            self.assertFalse(a[key])

    def test_conflict_blocks_all_network(self):
        with tempfile.TemporaryDirectory() as tmp:
            a=defaultdict(dict);b=defaultdict(int);key=next(iter(w.jobs()))
            for raw in (b"{}",b'{"different":true}'):
                r=fixture(key,raw);a[key][r["raw_sha256"]]=(raw,r,inspect(key,raw))
            def forbidden(*_):self.fail("network must not be called")
            q=w.reconcile(Path(tmp)/"output",a,b,retrieve=True,fetcher=forbidden)
            self.assertEqual(q["http_request_attempts"],0)
            self.assertEqual(q["entries"][0]["status"],"SOURCE_REVIEW")

    def test_only_missing_requested_and_stop_on_error(self):
        with tempfile.TemporaryDirectory() as tmp:
            a=defaultdict(dict);b=defaultdict(int);keys=list(w.jobs());raw=b"{}"
            r=fixture(keys[0],raw)
            a[keys[0]][r["raw_sha256"]]=(raw,r,inspect(keys[0],raw))
            calls=[];pauses=[]
            def fetch(url,params):
                calls.append((url,params))
                if len(calls)==2:raise TimeoutError()
                return raw
            q=w.reconcile(Path(tmp)/"output",a,b,retrieve=True,fetcher=fetch,
                inspector=inspect,pause=pauses.append,clock=lambda:datetime(2026,12,5,tzinfo=timezone.utc))
            self.assertEqual(calls,[w.jobs()[k] for k in keys[1:3]])
            self.assertEqual(pauses,[20])
            self.assertEqual(q["verified_source_candidates"],2)
            self.assertEqual(q["automatic_retries"],0)
            self.assertEqual(q["model_release"],"BLOCKED")
            self.assertFalse(q["feature_recomputation_executed"])

if __name__=="__main__":unittest.main()
