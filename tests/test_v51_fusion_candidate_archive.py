import unittest
from datetime import datetime,timezone,timedelta
from decimal import Decimal
from pathlib import Path
from tempfile import TemporaryDirectory
from scripts import v51_fusion_candidate_archive as f

class FusionCandidateArchive(unittest.TestCase):
    def fixture(self):
        d={"2330":{"market":"twse","valuation":{"market":"twse","name_verified":True,
            "pe":Decimal("20"),"pb":Decimal("4"),"yield_pct":Decimal("2")}}}
        x={"2330":{"income":{"period":"2026-09-30","first_seen":"2026-11-21T14:07:00+08:00",
            "eps_ytd":Decimal("10")}}}
        return d,x

    def test_candidate_values_and_timestamps(self):
        d,x=self.fixture()
        r=f.make_rows(d,x,f.SIGNAL)[0]
        self.assertEqual(r["values"],[None,"10",None,None,"20","4","2"])
        self.assertTrue(r["source_times"]["valuation"]["close_crosschecked"])
        self.assertEqual(r["source_times"]["valuation"]["captured_at_utc"],f.PINS["twse"][2])

    def test_future_and_identity_rejected(self):
        d,x=self.fixture()
        x["2330"]["income"]["first_seen"]="2026-12-01T13:31:00+08:00"
        with self.assertRaisesRegex(ValueError,"FUSION_FUTURE_OBSERVATION"):
            f.make_rows(d,x,f.SIGNAL)
        d,x=self.fixture()
        d["2330"]["valuation"]["name_verified"]=False
        with self.assertRaisesRegex(ValueError,"FUSION_VALUATION_IDENTITY"):
            f.make_rows(d,x,f.SIGNAL)

    def test_creation_not_backdated(self):
        with self.assertRaisesRegex(ValueError,"FUSION_CREATION_TIME"):
            f.payload([],"a","b",f.FLOOR-timedelta(seconds=1))
        with self.assertRaisesRegex(ValueError,"FUSION_CREATION_TIME"):
            f.payload([],"a","b",f.FLOOR.replace(tzinfo=None))

    def test_seal_replay_preserves_original_and_rejects_drift(self):
        d,x=self.fixture()
        rows=f.make_rows(d,x,f.SIGNAL)
        now=f.FLOOR+timedelta(days=1)
        with TemporaryDirectory() as path:
            root=Path(path)
            a,p,new=f.archive(root,b"k"*32,rows,"a"*64,"b"*64,now)
            self.assertTrue(new)
            b,q,new=f.archive(root,b"k"*32,rows,"a"*64,"b"*64,now+timedelta(hours=1))
            self.assertFalse(new)
            self.assertEqual((a,p),(b,q))
            with self.assertRaisesRegex(ValueError,"FUSION_ARCHIVE_PARITY"):
                f.archive(root,b"k"*32,rows,"a"*64,"c"*64,now)
