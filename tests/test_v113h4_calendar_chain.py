import unittest
from datetime import datetime,timezone
from pathlib import Path
from tempfile import TemporaryDirectory
from scripts import v113h4_calendar_chain as h
from tests.test_v113d6_post_cutoff_research_inference import fixture as models_fixture
from tests.test_v113f1_checkpoint_resume import fixture

class CalendarChain(unittest.TestCase):
    def test_schedule(self):
        days=h.schedule()
        self.assertEqual(len(days),18)
        self.assertEqual((days[0],days[-1]),("2026-12-07","2026-12-31"))
        self.assertEqual(h.next_day("2026-12-11"),"2026-12-14")
        self.assertEqual(h.next_day("2026-12-24"),"2026-12-28")
        self.assertNotIn("2026-12-25",days)
        with self.assertRaisesRegex(ValueError,"CALENDAR_SCOPE_OR_EXHAUSTED"):h.next_day("2026-12-31")

    def test_skip_or_holiday_rejected(self):
        stamp=datetime(2026,12,28,12,tzinfo=timezone.utc)
        for day in ("2026-12-25","2026-12-29"):
            with self.assertRaisesRegex(ValueError,"CALENDAR_NEXT_SESSION"):h.gate("2026-12-24",day,stamp)
        self.assertEqual(h.gate("2026-12-24","2026-12-28",stamp).hour,20)

    def test_time_gate(self):
        with self.assertRaisesRegex(ValueError,"CAPTURE_NOT_YET_ALLOWED"):
            h.gate(h.ASOF,"2026-12-07",datetime(2026,12,7,11,59,tzinfo=timezone.utc))
        with self.assertRaisesRegex(ValueError,"CLOCK_SCOPE"):
            h.gate(h.ASOF,"2026-12-07",datetime(2026,12,7,20))

    def test_three_sessions_and_parent_chain(self):
        with TemporaryDirectory() as t:
            result=h.run(Path(t),models_fixture()[1])
            self.assertEqual((result["feature_rows"],result["score_rows"],result["checkpoint_reopens"]),(72,144,3))
            rows=result["synthetic_sessions"]
            self.assertEqual([r["date"] for r in rows],h.schedule()[:3])
            self.assertEqual([r["parent_marker_sha256"] for r in rows],[None,rows[0]["marker_sha256"],rows[1]["marker_sha256"]])
            self.assertTrue(result["all_checkpoints_reverified"])

    def test_wrong_parent_and_ciphertext(self):
        cal,rec,chip,queue,template,_,_=fixture()
        state,groups,scores=h.advance((cal,rec,chip,queue),h.synthetic_source(template,"2026-12-07",0),models_fixture()[1],"2026-12-07")
        with TemporaryDirectory() as t:
            dest=Path(t)/"state";secret=b"a"*32
            pin=h.publish(dest,secret,state,groups,scores,None,"0"*64)
            with self.assertRaisesRegex(ValueError,"CHAIN_BINDING"):
                h.reopen(dest,secret,pin,"f"*64)
            self.assertEqual(h.reopen(dest,secret,pin,None),(state,groups,scores))
            with self.assertRaises(FileExistsError):
                h.publish(dest,secret,state,groups,scores,None,"0"*64)
            p=dest/"institutional.v51seed";raw=bytearray(p.read_bytes());raw[-1]^=1;p.write_bytes(raw)
            with self.assertRaisesRegex(ValueError,"CHECKPOINT_CIPHERTEXT_PIN"):
                h.reopen(dest,secret,pin,None)

if __name__=="__main__":unittest.main()
