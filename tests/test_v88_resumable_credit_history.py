import hashlib
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from scripts import v88_resumable_credit_history as v
from tests.test_v87_tpex_history_semantic_replay import body,cr
from tests.test_v80_credit_source_candidates import twbody

D,E="2026-11-23","2026-11-24"
R={"8937":"tpex","3290":"tpex","2330":"twse"}
J=(D,"tpex","credit")
KEY=b"k"*32

class ResumableHistory(unittest.TestCase):
    def test_plan(self):
        a=v.plan([D,E],D,E)
        self.assertEqual(len(a),8)
        self.assertEqual(a[0],(D,"twse","credit"))
        self.assertEqual(a[-1],(E,"tpex","sbl"))
    def test_calendar_gate(self):
        with self.assertRaisesRegex(ValueError,"CALENDAR_SCOPE"):
            v.plan([D,E],D,"2026-11-25")
        with self.assertRaisesRegex(ValueError,"CALENDAR_SCOPE"):
            v.plan([D,E],E,D)
    def test_window_limit(self):
        dates=["2026-10-%02d"%i for i in range(1,22)]
        with self.assertRaisesRegex(ValueError,"WINDOW_LIMIT"):
            v.plan(dates,dates[0],dates[-1])
    def test_date_specific_jobs(self):
        self.assertEqual(v.job("2022-12-02","tpex","credit")[1]["d"],"111/12/02")
        self.assertEqual(v.job("2022-12-02","twse","sbl")[1]["date"],"20221202")
    def test_parser(self):
        a,s=v.parse(body("credit"),D,"tpex","credit",R)
        self.assertEqual(a[0]["market"],"tpex")
        self.assertEqual(s["candidate_rows"],1)
        raw=json.loads(twbody())
        raw["date"]=D.replace("-","")
        a,s=v.parse(json.dumps(raw).encode(),D,"twse","credit",R)
        self.assertEqual(a[0]["market"],"twse")
    def test_transition_market_scope(self):
        a=[{"stock_id":"8937","current_margin":10,"current_short":5}]
        b=[{"stock_id":"8937","previous_margin":9,"previous_short":5}]
        c=v.transition(a,b,"tpex","credit",R)
        self.assertEqual(c["current_margin"],{"DIFFERENT":1,"MISSING_ENDPOINT":1})
        self.assertEqual(c["current_short"],{"MATCH":1,"MISSING_ENDPOINT":1})
    def test_budget_pause(self):
        with tempfile.TemporaryDirectory() as tmp,patch.object(v,"fetch") as f:
            result=v.execute(Path(tmp),[J],0,{},R,KEY)
            self.assertEqual(result["status"],"V88_HISTORY_WINDOW_BUDGET_PAUSED")
            self.assertEqual(result["http_request_attempts"],0)
            f.assert_not_called()
    def test_seed_reuse(self):
        raw=body("credit")
        rows,_=v.parse(raw,*J,R)
        known={J:(rows,raw,hashlib.sha256(raw).hexdigest(),"2026-12-03T04:55:00+00:00","V87")}
        with tempfile.TemporaryDirectory() as tmp,patch.object(v,"fetch") as f:
            result=v.execute(Path(tmp),[J],0,known,R,KEY)
            self.assertEqual(result["status"],"V88_HISTORY_WINDOW_COMPLETE")
            self.assertEqual(result["source_origin_counts"],{"V87":1})
            f.assert_not_called()
    def test_capture_and_replay(self):
        raw=body("credit")
        with tempfile.TemporaryDirectory() as tmp,patch.object(v,"fetch",return_value=raw) as f:
            root=Path(tmp)
            a=v.execute(root,[J],1,{},R,KEY)
            b=v.execute(root,[J],0,{},R,KEY)
            self.assertEqual(a["status"],"V88_HISTORY_WINDOW_COMPLETE")
            self.assertEqual(a["source_origin_counts"],{"NEW":1})
            self.assertEqual(b["source_origin_counts"],{"V88_CACHE":1})
            self.assertEqual(b["http_request_attempts"],0)
            self.assertEqual(a["batches"][0]["sha256"],b["batches"][0]["sha256"])
            f.assert_called_once()
    def test_failed_capture_never_retried(self):
        with tempfile.TemporaryDirectory() as tmp,patch.object(v,"fetch",return_value=b"{}") as f:
            root=Path(tmp)
            a=v.execute(root,[J],1,{},R,KEY)
            b=v.execute(root,[J],1,{},R,KEY)
            self.assertEqual(a["status"],"V88_HISTORY_WINDOW_BLOCKED")
            self.assertEqual(b["first_failure"]["error_code"],"BLOCKED_JOB_REVIEW")
            self.assertEqual(b["http_request_attempts"],0)
            f.assert_called_once()
    def test_incomplete_job_never_retried(self):
        with tempfile.TemporaryDirectory() as tmp,patch.object(v,"fetch") as f:
            root=Path(tmp)
            (root/"-".join(J)).mkdir()
            a=v.execute(root,[J],1,{},R,KEY)
            self.assertEqual(a["first_failure"]["error_code"],"INCOMPLETE_JOB_REVIEW")
            f.assert_not_called()
    def test_raw_tamper_never_retried(self):
        with tempfile.TemporaryDirectory() as tmp,patch.object(v,"fetch",return_value=body("credit")) as f:
            root=Path(tmp)
            a=v.execute(root,[J],1,{},R,KEY)
            self.assertEqual(a["status"],"V88_HISTORY_WINDOW_COMPLETE")
            (root/"-".join(J)/"source.json").write_bytes(b"{}")
            b=v.execute(root,[J],1,{},R,KEY)
            self.assertEqual(b["first_failure"]["error_code"],"JOB_RAW_PIN")
            f.assert_called_once()
    def test_storage_gate(self):
        with tempfile.TemporaryDirectory() as tmp,patch.object(v,"MAX_STORE",0),patch.object(v,"fetch") as f:
            a=v.execute(Path(tmp),[J],1,{},R,KEY)
            self.assertEqual(a["first_failure"]["error_code"],"STORAGE_GATE")
            f.assert_not_called()

if __name__=="__main__":
    unittest.main()
