import unittest
from datetime import datetime,timezone
from pathlib import Path
from tempfile import TemporaryDirectory
from scripts import v113h9_schedule_monitor as m

DAY="2026-12-07"
def at(day=7,hour=12,minute=5):
    return datetime(2026,12,day,hour,minute,tzinfo=timezone.utc)

def complete(root,day=DAY):
    pins={}
    for path,k in zip(m.b.stage_paths(root,day),m.KEYS,strict=True):
        path.parent.mkdir(parents=True,exist_ok=True);path.write_bytes(b"fixture")
        pins[k]=m.f.file_sha(path)
    q=root/m.b.WORK;q.mkdir(exist_ok=True)
    r={"date":day,"parent_bundle_sha256":m.b.PARENT_SHA,
        "status":"V113H8_DATED_RESEARCH_BUNDLE_COMPLETE","bundle_complete":True,
        "trade_authorized":False,"model_release":"BLOCKED","stage_pins":pins}
    m.o.write(q/(day+".json"),r)

class Monitor(unittest.TestCase):
    def test_calendar_plan_no_future_authorization(self):
        rows=m.schedule()
        self.assertEqual(len(rows),18)
        self.assertEqual(rows[0]["scheduled_local_time"],"2026-12-07T20:05:00+08:00")
        self.assertEqual(rows[-1]["date"],"2026-12-31")
        self.assertNotIn("2026-12-25",[z["date"] for z in rows])
        self.assertTrue(all(z["mode"]=="READ_ONLY_MONITOR" and not z["research_run_authorized"] for z in rows))

    def test_taipei_gate_and_missed_session(self):
        with TemporaryDirectory() as t:
            root=Path(t)
            for now,status in [(at(5),"WAITING_SCHEDULE"),(at(7,12,4),"WAITING_SCHEDULE"),
                (at(),"DUE_MANUAL_RESEARCH_RUN"),(at(8,0),"MISSED_SESSION_REVIEW")]:
                r=m.progress(root,now,free_bytes=2**40)
                self.assertEqual(r["status"],status)
                self.assertEqual(r["next_scheduled_date"],DAY)
                self.assertFalse(r["research_run_authorized"])
            self.assertEqual(list(root.iterdir()),[])

    def test_low_disk_threshold(self):
        with TemporaryDirectory() as t:
            r=m.progress(Path(t),at(),free_bytes=m.o.MIN_FREE)
            self.assertEqual(r["status"],"LOW_DISK_REVIEW")

    def test_lock_and_legacy_workspace_preserved(self):
        with TemporaryDirectory() as t:
            q=Path(t);lock=q/(m.h.WORK+".lock");lock.mkdir()
            self.assertEqual(m.progress(q,at(),free_bytes=2**40)["status"],"LOCK_PRESENT_REVIEW")
            self.assertTrue(lock.is_dir());lock.rmdir()
            (q/m.o.WORK).mkdir()
            self.assertEqual(m.progress(q,at(),free_bytes=2**40)["status"],"LEGACY_WORKSPACE_REVIEW")

    def test_partial_stage_preserved(self):
        with TemporaryDirectory() as t:
            q=Path(t);p=q/m.h.WORK/DAY/"sources";p.mkdir(parents=True)
            x=p/"raw.json";x.write_bytes(b"keep")
            r=m.progress(q,at(),free_bytes=2**40)
            self.assertEqual(r["status"],"PARTIAL_OR_UNPUBLISHED_DAY_REVIEW")
            self.assertEqual(x.read_bytes(),b"keep")

    def test_completed_marker_and_tamper(self):
        with TemporaryDirectory() as t:
            q=Path(t);complete(q)
            r=m.progress(q,at(),free_bytes=2**40)
            self.assertEqual(r["completed_marker_sessions"],1)
            self.assertEqual(r["latest_marker_date"],DAY)
            self.assertEqual(r["next_scheduled_date"],"2026-12-08")
            self.assertEqual(r["status"],"WAITING_SCHEDULE")
            self.assertFalse(r["authenticated_checkpoint_verified"])
            m.b.stage_paths(q,DAY)[0].write_bytes(b"tamper")
            with self.assertRaisesRegex(ValueError,"STAGE_PIN_DRIFT"):
                m.progress(q,at(),free_bytes=2**40)

    def test_skipped_and_future_workspace_refused(self):
        with TemporaryDirectory() as t:
            q=Path(t);p=q/m.h.WORK/"2026-12-08";p.mkdir(parents=True)
            with self.assertRaisesRegex(ValueError,"STAGE_DATE_GAP"):
                m.progress(q,at(),free_bytes=2**40)
        with TemporaryDirectory() as t:
            q=Path(t);complete(q)
            with self.assertRaisesRegex(ValueError,"FUTURE_BUNDLE"):
                m.progress(q,at(5),free_bytes=2**40)

    def test_missing_prior_file_refused(self):
        with TemporaryDirectory() as t:
            q=Path(t);complete(q)
            m.b.stage_paths(q,DAY)[1].unlink()
            with self.assertRaisesRegex(ValueError,"FILE_SCOPE"):
                m.progress(q,at(),free_bytes=2**40)

if __name__=="__main__":unittest.main()
