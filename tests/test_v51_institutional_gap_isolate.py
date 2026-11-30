import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.error import HTTPError,URLError
from scripts.v51_institutional_gap_isolate import OUTPUT,TARGETS,DEFERRED,validate_isolated
from scripts.v51_institutional_gap_resume import retrieve

class Isolated(unittest.TestCase):
    def test_two_transient_failures_stop(self):
        with TemporaryDirectory() as tmp:
            calls=[];pauses=[]
            def fail(p):
                calls.append(p["date"])
                raise URLError(TimeoutError())
            r=retrieve(Path(tmp),fetcher=fail,pause=pauses.append,dates=TARGETS,output=OUTPUT,interval=20)
            self.assertEqual(calls,["20240502","20240628"])
            self.assertEqual(pauses,[20])
            self.assertEqual(len(validate_isolated(r)),2)
            self.assertNotIn(DEFERRED.replace("-",""),calls)
    def test_http_limit_stops_immediately(self):
        with TemporaryDirectory() as tmp:
            def fail(p):
                raise HTTPError("https://www.twse.com.tw",429,"limited",{},None)
            r=retrieve(Path(tmp),fetcher=fail,pause=lambda _:None,dates=TARGETS,output=OUTPUT,interval=20)
            self.assertEqual(len(validate_isolated(r)),1)
            self.assertEqual(r["entries"][0]["http_status"],429)
            r["entries"].append({"market":"twse","date":TARGETS[1],"status":"arithmetic_match"})
            r["http_request_attempts"]=2
            with self.assertRaises(ValueError):
                validate_isolated(r)
    def test_wrong_date_rejected(self):
        r={"entries":[{"market":"twse","date":DEFERRED,"status":"blocked"}],"http_request_attempts":1,"tpex_http_requests":0,"tls_verification_required":True,"research_only":True}
        with self.assertRaises(ValueError):
            validate_isolated(r)
