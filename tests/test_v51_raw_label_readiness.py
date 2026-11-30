import unittest
from datetime import date,timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
from scripts.v51_raw_label_readiness import Paths,analyze
from scripts.v51_research_snapshot import write_snapshot
from scripts.v51_raw_factor_snapshot import build
from tests.test_v51_technical_research import KEY,row

DAYS=[(date(2025,1,1)+timedelta(days=i)).isoformat() for i in range(270)]
class LabelPaths(unittest.TestCase):
    def test_gap_and_censor_are_not_valid_labels(self):
        a=Paths(DAYS)
        for i,d in enumerate(DAYS):
            if i!=245:
                a.price(row(d))
        a.feature(["twse","2330",DAYS[239],[]])
        a.feature(["twse","2330",DAYS[240],[]])
        r=a.report({"twse":2})["markets"]["twse"]
        self.assertEqual(r["5"]["complete_raw_path"],1)
        self.assertEqual(r["5"]["missing_future_session"],1)
        self.assertEqual(r["20"]["missing_future_session"],2)
        b=Paths(DAYS)
        for d in DAYS:
            b.price(row(d))
        b.feature(["twse","2330",DAYS[-1],[]])
        self.assertEqual(b.stats["twse"]["5"]["right_censored"],1)
    def test_missing_warmup_rejected(self):
        a=Paths(DAYS)
        for d in DAYS[1:]:
            a.price(row(d))
        with self.assertRaises(ValueError):
            a.feature(["twse","2330",DAYS[239],[]])
    def test_authenticated_join_and_counts(self):
        with TemporaryDirectory() as root:
            price=Path(root)/"p.v51enc"
            factor=Path(root)/"f.v51fenc"
            p=write_snapshot(price,KEY,[row(d) for d in DAYS],DAYS,{"twse":270})
            f=build(price,factor,KEY,DAYS,{"twse":270},p["rows_sha256"],{"twse":31})
            r=analyze(price,factor,KEY,DAYS,{"twse":270},p["rows_sha256"],{"twse":31},f["vectors_sha256"])
            self.assertEqual(r["markets"]["twse"]["5"]["complete_raw_path"],26)
            self.assertEqual(r["markets"]["twse"]["20"]["complete_raw_path"],11)
            self.assertEqual(r["approved_training_rows"],0)
            with self.assertRaises(ValueError):
                analyze(price,factor,KEY,DAYS,{"twse":270},p["rows_sha256"],{"twse":31},"0"*64)
