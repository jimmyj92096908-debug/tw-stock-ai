import tempfile
import unittest
from pathlib import Path
from scripts.v51_daily_bundle_review import review
from tests import test_v51_daily_end_to_end as e2e

class BundleReview(unittest.TestCase):
    def test_recompute_all_scores_and_no_private_rows(self):
        data=e2e.fixture()
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)
            _,marker,_,_,_=e2e.DailyEndToEnd().run_fixture(root,data,e2e.SIGNAL)
            result=review(root,marker,e2e.KEY,data[0]+[e2e.SIGNAL],data[-1],data[2])
            self.assertEqual(result["counts"]["score_rows"],40)
            self.assertTrue(result["archive_score_parity"])
            self.assertFalse(result["trade_authorized"])
            self.assertNotIn("scores",result)
            self.assertNotIn("feature_rows",result)

    def test_reject_wrong_parent_features_and_modified_archive(self):
        data=e2e.fixture()
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)
            _,marker,archive,_,_=e2e.DailyEndToEnd().run_fixture(root,data,e2e.SIGNAL)
            args=(root,marker,e2e.KEY,data[0]+[e2e.SIGNAL],data[-1])
            with self.assertRaisesRegex(ValueError,"REVIEW_PARENT"):
                review(*args,data[2],parent_seed="wrong")
            chip=[list(r) for r in data[2]]
            chip[0]=[*chip[0][:2],[0.,0.,0.]]
            with self.assertRaisesRegex(ValueError,"REVIEW_FEATURE_PARITY"):
                review(*args,chip)
            raw=bytearray(archive.read_bytes())
            raw[-1]^=1
            archive.write_bytes(raw)
            with self.assertRaisesRegex(ValueError,"BUNDLE_MARKER_ARTIFACT_DRIFT"):
                review(*args,data[2])
