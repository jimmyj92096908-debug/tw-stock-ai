import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.error import URLError
from scripts.v51_institutional_gap_continue import validate_report,OUTPUT,DATES,check_baseline,PINS
from scripts.v51_institutional_gap_resume import retrieve

class Continue(unittest.TestCase):
    def test_retrieval_scope_and_stop(self):
        with TemporaryDirectory() as tmp:
            root=Path(tmp)
            calls=[]
            def fail(p):
                calls.append(p)
                raise URLError(ConnectionResetError())
            r=retrieve(root,fetcher=fail,pause=lambda _:None,dates=DATES[3:],output=OUTPUT,interval=12)
            self.assertEqual(calls[0]["date"],"20240430")
            self.assertEqual(r["http_request_attempts"],1)
            self.assertEqual(len(validate_report(r,DATES[3:])),1)
            with self.assertRaises(FileExistsError):
                retrieve(root,fetcher=fail,dates=DATES[3:],output=OUTPUT,interval=12)
            with self.assertRaises(ValueError):
                retrieve(root,fetcher=fail,dates=DATES[:1],output=OUTPUT,interval=12)
            self.assertEqual(len(calls),1)
    def test_report_order(self):
        r={"entries":[{"market":"twse","date":DATES[0],"status":"blocked"}],"http_request_attempts":1,"tpex_http_requests":0,"tls_verification_required":True,"research_only":True}
        with self.assertRaises(ValueError):
            validate_report(r,DATES[3:])
    def test_pin_drift(self):
        keys=("verified_repair_dates","arithmetic_rows","strict20_window_rows","strict20_window_dates","arithmetic_rows_sha256","strict20_windows_sha256")
        r={"markets":{m:dict(zip(keys,p)) for m,p in PINS.items()}}
        check_baseline(r)
        r["markets"]["twse"]["arithmetic_rows"]+=1
        with self.assertRaises(ValueError):
            check_baseline(r)
