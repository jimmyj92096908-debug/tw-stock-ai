import copy
import hashlib
from http.client import HTTPConnection
from http.server import ThreadingHTTPServer
import json
import math
from pathlib import Path
from tempfile import TemporaryDirectory
import threading
import unittest
from unittest.mock import patch
from scripts import v115a_local_research_app as a

def fixture():
    cohorts=[]
    for i,n in enumerate(a.COUNTS):
        rows=[{"stock_id":str(2000+j),"score":float(n-j),"rank":j+1,
            "research_top20":j<math.ceil(n*.2)} for j in range(n)]
        cohorts.append({"market":("twse","tpex")[i%2],"date":a.DATES[i//2],
            "cohort_rows":n,"historical_replay_only":True,
            "scores":{"5":rows,"20":copy.deepcopy(rows)}})
    return {"status":"V113D6_POST_CUTOFF_HISTORICAL_INFERENCE_COMPLETE",
        "frozen_artifact_sha256":a.ARTIFACT,"training_cutoff":"2026-11-27",
        "latest_historical_signal_date":a.DATES[-1],"scored_feature_rows":7123,
        "score_rows":14246,"latest_cohort_rows":1414,"historical_replay_only":True,
        "trade_authorized":False,"prospective_protocol_activated":False,
        "independent_out_of_sample_performance_verified":False,"eligible_roster_verified":False,
        "model_release":"BLOCKED","cohorts":cohorts,"private_marker":"not exposed"}

class App(unittest.TestCase):
    def test_projection_is_read_only_and_minimal(self):
        r=a.project(fixture())
        self.assertEqual(r["score_rows"],14246)
        self.assertEqual(len(r["groups"]),10)
        self.assertFalse(r["live_data"])
        self.assertFalse(r["trade_authorized"])
        self.assertNotIn("private_marker",r)
        self.assertEqual(r["model_release"],"BLOCKED")

    def test_rank_and_exclusions(self):
        for field,value in (("stock_id","1589"),("stock_id","1808"),("rank",9),
            ("score",float("nan")),("research_top20",False)):
            r=fixture();r["cohorts"][0]["scores"]["5"][0][field]=value
            with self.assertRaises(ValueError):a.project(r)

    def test_horizon_roster(self):
        r=fixture();r["cohorts"][0]["scores"]["20"][0]["stock_id"]="9999"
        with self.assertRaisesRegex(ValueError,"HORIZON_ROSTER"):a.project(r)

    def test_report_pin(self):
        with TemporaryDirectory() as t:
            p=Path(t)/a.REPORT;raw=json.dumps(fixture()).encode();p.write_bytes(raw)
            with patch.object(a,"PIN",hashlib.sha256(raw).hexdigest()):
                self.assertEqual(a.load(Path(t))["score_rows"],14246)
                p.write_bytes(raw+b" ")
                with self.assertRaisesRegex(ValueError,"REPORT_PIN"):a.load(Path(t))

    def test_http_scope(self):
        with ThreadingHTTPServer(("127.0.0.1",0),a.BaseHTTPRequestHandler) as server:
            port=server.server_port
            server.RequestHandlerClass=a.handler(a.project(fixture()),b"test dashboard",port)
            thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
            try:
                def request(method,path,headers=None):
                    conn=HTTPConnection("127.0.0.1",port,timeout=5)
                    try:
                        conn.request(method,path,headers=headers or {})
                        r=conn.getresponse();return r.status,r.read(),dict(r.getheaders())
                    finally:conn.close()
                self.assertEqual(request("GET","/")[0],200)
                status,raw,headers=request("GET","/api/research")
                self.assertEqual(status,200)
                self.assertFalse(json.loads(raw)["trade_authorized"])
                self.assertEqual(headers["Cache-Control"],"no-store")
                self.assertNotIn("Access-Control-Allow-Origin",headers)
                self.assertEqual(request("GET","/api/research",{"Host":"evil.invalid"})[0],403)
                self.assertEqual(request("GET","/api/research",{"Sec-Fetch-Site":"cross-site"})[0],403)
                self.assertEqual(request("GET","/../private.twsekey")[0],404)
                self.assertEqual(request("POST","/api/research")[0],405)
            finally:
                server.shutdown();thread.join(timeout=5)

    def test_ui_asset_no_external_dependencies(self):
        html=a.ASSET.read_text(encoding="utf-8")
        self.assertIn('fetch("/api/research"',html)
        self.assertIn("歷史模型重現",html)
        self.assertNotIn("innerHTML",html)
        self.assertNotIn("https://",html)

if __name__=="__main__":unittest.main()
