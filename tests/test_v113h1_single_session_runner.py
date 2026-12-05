import unittest
from copy import deepcopy
from datetime import datetime,timezone
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from scripts import v113h1_single_session_runner as r
from tests.test_v113f1_checkpoint_resume import fixture
from tests.test_v113d6_post_cutoff_research_inference import fixture as model_fixture

def candidate():
    cal,records,chip,queue,source,_,_=fixture()
    return (cal,records,chip,queue),source,model_fixture()[1]

class Runner(unittest.TestCase):
    def test_transition_frozen_score_counts_and_no_mutation(self):
        args=candidate();before=deepcopy(args[:2])
        state,groups,scores,counts=r.transition(*args,minimum=1)
        self.assertEqual(args[:2],before)
        self.assertEqual(state[0][-1],r.DAY)
        self.assertEqual(len(state[1]),24)
        self.assertEqual(sum(g["joined_feature_rows"] for g in groups),24)
        self.assertEqual(sum(len(rows) for g in scores for rows in g["scores"].values()),48)
        self.assertEqual(scores,r.score(groups,args[2],r.DAY,r.f.DAY))

    def test_group_lag_or_hash_drift(self):
        args=candidate();_,groups,_,_=r.transition(*args,minimum=1)
        for field,value in (("chip_source_date",r.DAY),("feature_sha256","0"*64)):
            g=deepcopy(groups);g[0][field]=value
            with self.assertRaisesRegex(ValueError,"GROUP_SCOPE"):
                r.score(g,args[2],r.DAY,r.f.DAY)

    def test_early_capture_rejected_before_read(self):
        with patch.object(r.v.c.b.a,"pinned") as read:
            with self.assertRaisesRegex(ValueError,"CAPTURE_NOT_YET_ALLOWED"):
                r.load_capture(Path("unused"),"a"*64,datetime(2026,12,5,12,tzinfo=timezone.utc))
            read.assert_not_called()

    def test_capture_pin_rejected(self):
        with self.assertRaisesRegex(ValueError,"CAPTURE_PIN"):
            r.load_capture(Path("unused"),"not-a-pin",datetime(2026,12,7,12,tzinfo=timezone.utc))

    def test_encrypted_new_state_and_scores_readback(self):
        state,groups,scores,_=r.transition(*candidate(),minimum=1)
        with TemporaryDirectory() as t:
            dest=Path(t)/"new"
            marker=r.publish(dest,b"a"*32,state,groups,scores,"0"*64,synthetic=True)
            self.assertEqual(marker["kind"],"V113H1_TEST_ONLY")
            self.assertTrue(marker["synthetic_only"])
            self.assertEqual(r.verify(dest,b"a"*32,marker),(state,groups,scores))
            self.assertFalse((dest/"report.json").exists())
            with self.assertRaises(FileExistsError):
                r.publish(dest,b"a"*32,state,groups,scores,"0"*64,synthetic=True)
            broken=deepcopy(marker);broken["proof"]["scores_sha256"]="f"*64
            with self.assertRaisesRegex(ValueError,"NEW_BINDING"):
                r.verify(dest,b"a"*32,broken)
            path=dest/"institutional.v51seed"
            body=bytearray(path.read_bytes());body[-1]^=1;path.write_bytes(body)
            with self.assertRaisesRegex(ValueError,"CHECKPOINT_CIPHERTEXT_PIN"):
                r.verify(dest,b"a"*32,marker)

    def test_partial_write_has_no_completion_marker(self):
        state,groups,scores,_=r.transition(*candidate(),minimum=1)
        with TemporaryDirectory() as t:
            dest=Path(t)/"new"
            with patch.object(r.daily,"seal",side_effect=OSError("disk failure")):
                with self.assertRaises(OSError):
                    r.publish(dest,b"a"*32,state,groups,scores,"0"*64,synthetic=True)
            self.assertFalse((dest/"report.json").exists())

if __name__=="__main__":unittest.main()
