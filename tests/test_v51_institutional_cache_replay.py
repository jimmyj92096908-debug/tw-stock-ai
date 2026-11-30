import unittest
import json
import base64
import hashlib
from pathlib import Path
from tempfile import TemporaryDirectory
from scripts.v51_institutional_cache_replay import iso,replay,run

class ReplayTest(unittest.TestCase):
    def test_dates_and_tables(self):
        self.assertEqual(iso("114/01/02"),"2025-01-02")
        self.assertIsNone(iso("20250230"))
        obj={"date":"20250102","stat":"OK","fields":["code","net"],"data":[["2330",1],["2317"]]}
        s,t=replay(obj,"twse","2025-01-02")
        self.assertEqual(s,"DATE_AND_TABLE_STRUCTURE_MATCH")
        self.assertEqual(t[0]["equal_width_rows"],1)
        self.assertEqual(replay(obj,"twse","2025-01-03")[0],"RESPONSE_DATE_MISMATCH")
    def test_hash_bound_and_embedded(self):
        with TemporaryDirectory() as tmp:
            root=Path(tmp)
            a=root/"official-twse-institutional-cache";a.mkdir()
            b=root/"v3-tpex-institutional-official-cache";b.mkdir()
            raw=json.dumps({"date":"20250102","stat":"OK","fields":["code"],"data":[["2330"]]}).encode()
            (a/"20250102.response.json").write_bytes(raw)
            (a/"20250102.receipt.json").write_text(json.dumps({"response_sha256":hashlib.sha256(raw).hexdigest()}))
            body=json.dumps({"date":"114/01/02","stat":"ok","tables":[{"fields":["code"],"data":[["8937"]]}]}).encode()
            (b/"2025-01-02.json").write_text(json.dumps({"url":"https://www.tpex.org.tw/example","sha256":hashlib.sha256(body).hexdigest(),"raw_base64":base64.b64encode(body).decode()}))
            r=run(root,["2025-01-02"])
            self.assertEqual(r["markets"]["twse"]["date_structure_match_dates"],1)
            self.assertEqual(r["markets"]["tpex"]["date_structure_match_dates"],1)
            self.assertNotIn("2330",json.dumps(r))
            self.assertNotIn("8937",json.dumps(r))
            (a/"20250102.receipt.json").write_text(json.dumps({"response_sha256":"0"*64}))
            self.assertEqual(run(root,["2025-01-02"])["markets"]["twse"]["hash_bound_dates"],0)
