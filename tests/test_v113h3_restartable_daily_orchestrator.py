import unittest
from datetime import datetime,timezone
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock,patch
from scripts import v113h3_restartable_daily_orchestrator as o

class Orchestrator(unittest.TestCase):
    def test_exclusive_lock_and_cleanup(self):
        with TemporaryDirectory() as t:
            root=Path(t);q=root/(o.WORK+".lock")
            with o.lock(root):
                self.assertTrue(q.is_dir())
                with self.assertRaises(FileExistsError):
                    with o.lock(root):self.fail("duplicate owner")
            self.assertFalse(q.exists())

    def test_stale_lock_not_removed(self):
        with TemporaryDirectory() as t:
            root=Path(t);q=root/(o.WORK+".lock");q.mkdir()
            with self.assertRaises(FileExistsError):
                with o.lock(root):self.fail("stale lock acquired")
            self.assertTrue(q.is_dir())

    def test_controlled_exception_releases_lock(self):
        with TemporaryDirectory() as t:
            root=Path(t)
            with self.assertRaisesRegex(OSError,"interrupted"):
                with o.lock(root):raise OSError("interrupted")
            self.assertFalse((root/(o.WORK+".lock")).exists())

    def test_complete_directory_stage_not_reproduced(self):
        with TemporaryDirectory() as t:
            folder=Path(t)/"stage"
            def produce(q):
                q.mkdir();o.write(q/"report.json",{"complete":True})
            producer=Mock(side_effect=produce)
            verifier=lambda q:o.read(q/"report.json")
            for _ in range(2):
                self.assertEqual(o.directory_stage(folder,producer,verifier),{"complete":True})
            producer.assert_called_once_with(folder)

    def test_partial_stage_preserved_and_refused(self):
        with TemporaryDirectory() as t:
            q=Path(t)/"stage";q.mkdir();partial=q/"partial";partial.write_bytes(b"keep")
            producer=Mock();verifier=Mock()
            with self.assertRaisesRegex(ValueError,"INCOMPLETE_STAGE_REVIEW"):
                o.directory_stage(q,producer,verifier)
            producer.assert_not_called();verifier.assert_not_called()
            self.assertEqual(partial.read_bytes(),b"keep")

    def test_existing_report_exact_or_stop(self):
        with TemporaryDirectory() as t:
            q=Path(t)/"report.json";data={"source":"pin","complete":True}
            pin=o.file_stage(q,data)
            with patch.object(o,"write") as write:
                self.assertEqual(o.file_stage(q,data),pin)
                with self.assertRaisesRegex(ValueError,"STAGE_REPLAY_DRIFT"):
                    o.file_stage(q,{"source":"changed","complete":True})
                write.assert_not_called()
            self.assertEqual(o.read(q),data)

    def test_missing_earlier_stage_blocks_recovery(self):
        with TemporaryDirectory() as t:
            q=Path(t);(q/"state").mkdir()
            with self.assertRaisesRegex(ValueError,"MISSING_EARLIER_STAGE_REVIEW"):
                o.check_stage_order(q)
            (q/"sources").mkdir();o.check_stage_order(q)
            (q/"report.json").write_bytes(b"{}")
            with self.assertRaisesRegex(ValueError,"MISSING_EARLIER_STAGE_REVIEW"):
                o.check_stage_order(q)

    def test_reuse_capture_without_fetch(self):
        with TemporaryDirectory() as t:
            q=Path(t);folder=q/"sources";folder.mkdir()
            o.write(folder/"report.json",{"stub":True})
            now=lambda:datetime(2026,12,7,12,tzinfo=timezone.utc)
            with patch.object(o.h,"capture") as fetch,patch.object(o.r,"load_capture",return_value={"verified":True}) as load:
                pin,source=o.capture_stage(q,now)
                self.assertEqual(pin,o.r.f.file_sha(folder/"report.json"))
                self.assertEqual(source,{"verified":True})
                load.assert_called_once_with(folder,pin,now())
                fetch.assert_not_called()

    def test_early_run_stops_before_preflight(self):
        with patch.object(o,"preflight") as read:
            with self.assertRaisesRegex(ValueError,"CAPTURE_NOT_YET_ALLOWED"):
                o.run(Path("unused"),Path("unused"),now=lambda:datetime(2026,12,5,12,tzinfo=timezone.utc))
            read.assert_not_called()

if __name__=="__main__":unittest.main()
