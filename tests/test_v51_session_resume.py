import unittest
from datetime import datetime,timezone
from unittest.mock import patch
from pathlib import Path
from scripts.v51_session_resume import session_calendar,load_prior
from scripts.v51_daily_increment_research import time_gate,quote_jobs,advance,next_proof
from tests import test_v51_daily_seed_advance as fixture_module
from scripts.v51_mops_daily_score import digest,MANIFEST

class SessionResume(unittest.TestCase):
    def test_explicit_tail_and_wrong_order(self):
        base=["2026-11-27","2026-11-30"]
        tail=["2026-12-01","2026-12-02","2026-12-03"]
        self.assertEqual(session_calendar(base,tail,"2026-12-03"),base+tail[:-1])
        for bad in ([tail[1],tail[2]],tail[::-1],tail+[tail[-1]],["2026-12-01","2026-12-05"]):
            with self.assertRaises(ValueError):
                session_calendar(base,bad,bad[-1])
    def test_date_parameter_sources_and_time(self):
        signal="2026-12-02"
        jobs=quote_jobs(signal=signal)
        self.assertEqual(jobs[0][3]["date"],"20261202")
        self.assertEqual(jobs[1][3]["date"],"2026/12/02")
        self.assertTrue(time_gate(datetime(2026,12,2,7,30,tzinfo=timezone.utc),signal=signal))
        self.assertFalse(time_gate(datetime(2026,12,1,7,30,tzinfo=timezone.utc),signal=signal))
    def test_second_day_technical_advance(self):
        dates,r,b=fixture_module.DailySeedAdvance().fixture()
        _,state=advance(r,b,dates,with_state=True)
        row,new=advance(state,b,dates+["2026-12-01"],with_state=True,signal="2026-12-02",lag="2026-12-01")
        self.assertEqual(row[2],"2026-12-02")
        self.assertEqual(new["raw20"][-1][0],"2026-12-02")
        self.assertEqual(len(new["adjusted"]),242)
    def test_parent_date_binding(self):
        calendar=["2026-11-30","2026-12-01"]
        with patch("scripts.v51_session_resume.read_marker",return_value={"signal_date":"2026-11-30","technical_proof":{}}),patch("scripts.v51_session_resume.file_meta",return_value={}):
            with self.assertRaisesRegex(ValueError,"SESSION_PARENT_DATE_OR_PROOF"):
                load_prior(Path("."),Path("x"),b"x"*32,calendar)
    def test_proof_binds_parent(self):
        p=next_proof([],[],{},[],signal="2026-12-02",parent_seed="a",parent_chip="b",parent_marker="c")
        self.assertEqual((p["signal_date"],p["parent_seed_records_sha256"],p["parent_chip_ciphertext_sha256"],p["parent_completion_marker_sha256"]),("2026-12-02","a","b","c"))
