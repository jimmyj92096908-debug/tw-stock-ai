import tempfile
import unittest
from pathlib import Path
from datetime import datetime,timezone
from tests.test_v51_dashboard_fundamentals import DashboardFundamentals
from scripts.v51_fundamental_cache import save,load,path_for

class FundamentalCache(unittest.TestCase):
    def fixture(self):
        d,r=DashboardFundamentals().fixture()
        for seq in r.values():
            for row in seq:
                row["latest"]=1
        return d,r

    def test_roundtrip_no_overwrite(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)
            details,rows=self.fixture()
            a=save(root,b"x"*32,details,"2026-12-01",rows)
            p=path_for(root,"2026-12-01")
            before=p.read_bytes()
            self.assertNotIn(b"2330",before)
            self.assertEqual(load(root,b"x"*32,details,"2026-12-01"),a)
            with self.assertRaises(ValueError):
                save(root,b"x"*32,details,"2026-12-01",rows)
            self.assertEqual(p.read_bytes(),before)

    def test_cohort_and_wrong_key(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)
            details,rows=self.fixture()
            save(root,b"x"*32,details,"2026-12-01",rows)
            with self.assertRaisesRegex(ValueError,"FUND_CACHE_BINDING"):
                load(root,b"x"*32,{"2330":details["2330"]},"2026-12-01")
            with self.assertRaises(Exception):
                load(root,b"y"*32,details,"2026-12-01")

    def test_late_row_blocks_publication(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)
            details,rows=self.fixture()
            rows["income"][0]["first_observed_at"]=datetime(2026,12,1,5,31,tzinfo=timezone.utc)
            with self.assertRaisesRegex(ValueError,"FUNDAMENTAL_PROVENANCE"):
                save(root,b"x"*32,details,"2026-12-01",rows)
            self.assertFalse(path_for(root,"2026-12-01").exists())
