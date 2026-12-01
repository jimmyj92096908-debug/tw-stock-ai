import tempfile
import unittest
from pathlib import Path
from scripts.v51_daily_bundle import file_meta,sums_from_queue,read_marker,complete,verify_payloads
from scripts.v51_next_lagged_chip import seal
from scripts.v51_mops_daily_score import MANIFEST

class DailyBundle(unittest.TestCase):
    def test_queue_exact_sums_and_duplicate(self):
        q=[["twse","2330",[[1,2,-3]]*20]]
        self.assertEqual(sums_from_queue(q),{("twse","2330"):(20,40,-60)})
        with self.assertRaises(ValueError):
            sums_from_queue(q+q)
        with self.assertRaises(ValueError):
            sums_from_queue([["twse","2330",[[True,2,3]]]])
    def test_file_hash_and_limit(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)
            p=root/"a.v51seed"
            p.write_bytes(b"abc")
            first=file_meta(root,p,3)
            p.write_bytes(b"xyz")
            self.assertNotEqual(file_meta(root,p,3),first)
            with self.assertRaises(ValueError):
                file_meta(root,p,2)
    def test_marker_binds_three_files_and_detects_tamper(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)
            key=b"x"*32
            entries={}
            for role in ("archive","technical","chip"):
                p=root/(role+".v51seed")
                p.write_bytes(role.encode())
                entries[role]=file_meta(root,p,100)
            marker={"schema":"V51_RESEARCH_BUNDLE_COMMIT_V1","research_only":True,
                    "trade_authorized":False,"prospective_holdout_started":False,
                    "manifest_sha256":MANIFEST,"artifacts":entries}
            path=root/"commit.v51seed"
            seal(path,key,marker)
            self.assertEqual(read_marker(root,path,key),marker)
            (root/"chip.v51seed").write_bytes(b"wrong")
            with self.assertRaisesRegex(ValueError,"BUNDLE_MARKER_ARTIFACT_DRIFT"):
                read_marker(root,path,key)
    def test_partial_never_publishes_marker(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)
            p=root/"a.v51seed"
            marker=root/"commit.v51seed"
            with self.assertRaisesRegex(ValueError,"BUNDLE_DISTINCT_PATHS"):
                complete(root,b"x"*32,[],{},[],{},p,p,p,marker)
            self.assertFalse(marker.exists())
    def test_reject_incomplete_report(self):
        from datetime import date,timedelta
        calendar=[(date(2026,12,1)-timedelta(days=i)).isoformat() for i in range(240,-1,-1)]
        with self.assertRaisesRegex(ValueError,"BUNDLE_REPORT"):
            verify_payloads(calendar,{},[],{}, {},{},[],{})
