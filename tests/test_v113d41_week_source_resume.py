from collections import Counter
from datetime import datetime,timezone
import hashlib
from pathlib import Path
import tempfile
import unittest
from scripts import v113d41_week_source_resume as r

def item(key,raw=b"{}"):
    url,params=r.w.jobs()[key]
    return raw,{"source":url,"params":params,"raw_sha256":hashlib.sha256(raw).hexdigest(),
        "size":len(raw),"captured_at_utc":"2026-12-05T00:00:00+00:00"},result(key,raw)

def result(key,raw):
    return {"status":"ARITHMETIC_CANDIDATE" if key[2]=="institutional" else
        "PARSED_DATED_QUOTE" if key[2] in ("quote","regular","full") else "PARSED_OBSERVED_EVENTS"}

def fixture():
    keys=[k for k in r.w.jobs() if k not in r.REVIEW][:14]
    admitted={k:item(k) for k in keys}
    found={r.FULL:{},r.FLOW:{r.FLOW_PIN:item(r.FLOW)}}
    return admitted,found,{k:Counter() for k in r.REVIEW},Counter()

def run(dest,args,fetch,pause=lambda _:None):
    return r.resume(dest,*args,fetcher=fetch,inspector=result,
        fingerprint=lambda raw:hashlib.sha256(raw).hexdigest(),pause=pause,
        clock=lambda:datetime(2026,12,5,tzinfo=timezone.utc))

class Resume(unittest.TestCase):
    def test_known_legacy_shape_only(self):
        rec=item(r.FULL)[1]
        self.assertEqual(r.normalized_receipt({**rec,"date":r.FULL[0],"http_status":200},r.FULL),rec)
        for bad in ({"date":"2026-12-01"},{"http_status":404},{"unknown":True}):
            with self.assertRaises(ValueError):r.normalized_receipt({**rec,**bad},r.FULL)

    def test_31_missing_only_requests_and_flow_first(self):
        with tempfile.TemporaryDirectory() as tmp:
            args=fixture();calls=[];pauses=[]
            def fetch(url,params):
                calls.append((url,params));return b"{}"
            q=run(Path(tmp)/"new",args,fetch,pauses.append)
            self.assertEqual(q["status"],"V113D41_WEEK_SOURCE_CANDIDATES_COMPLETE")
            self.assertEqual(q["verified_source_candidates"],45)
            self.assertEqual(q["http_request_attempts"],31)
            self.assertEqual(calls[:2],[r.w.jobs()[r.FULL],r.w.jobs()[r.FLOW]])
            self.assertEqual(len(set(r.w.signature(*v) for v in calls)),31)
            self.assertEqual(pauses,[20]*30)
            self.assertFalse(q["feature_recomputation_executed"])
            self.assertEqual(q["model_release"],"BLOCKED")

    def test_legacy_reuse_reduces_requests(self):
        with tempfile.TemporaryDirectory() as tmp:
            args=fixture();z=item(r.FULL)
            args[1][r.FULL][z[1]["raw_sha256"]]=z
            q=run(Path(tmp)/"new",args,lambda *_:b"{}")
            self.assertEqual(q["legacy_source_reused"],1)
            self.assertEqual(q["http_request_attempts"],30)
            self.assertEqual(q["verified_source_candidates"],45)

    def test_changed_flow_digest_stops_and_retains_raw(self):
        with tempfile.TemporaryDirectory() as tmp:
            dest=Path(tmp)/"new";args=fixture();calls=[]
            def fetch(url,params):
                calls.append((url,params))
                return b'{"changed":true}' if len(calls)==2 else b"{}"
            q=run(dest,args,fetch)
            self.assertEqual(q["http_request_attempts"],2)
            self.assertEqual(q["verified_source_candidates"],15)
            self.assertEqual(q["status"],"V113D41_WEEK_SOURCE_REVIEW")
            row=next(x for x in q["entries"] if r.key_of(x)==r.FLOW)
            self.assertEqual(row["error_code"],"FLOW_ROW_DIGEST_CHANGED")
            self.assertEqual((dest/("-".join(r.FLOW)+".response.json")).read_bytes(),b'{"changed":true}')

    def test_missing_prior_valid_flow_blocks_without_requests(self):
        with tempfile.TemporaryDirectory() as tmp:
            args=fixture();args[1][r.FLOW].clear();dest=Path(tmp)/"new"
            def forbidden(*_):self.fail("unexpected network")
            with self.assertRaisesRegex(ValueError,"PRIOR_VALID_FLOW_MISSING"):run(dest,args,forbidden)
            self.assertFalse(dest.exists())

if __name__=="__main__":unittest.main()
