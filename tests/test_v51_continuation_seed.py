import gzip
import hashlib
import tempfile
import unittest
from datetime import date,timedelta
from pathlib import Path
from fractions import Fraction
from cryptography.exceptions import InvalidTag
from scripts.v51_continuation_seed import (compact,unpack,replay_last,unzip_record,publish,readback,proof_for,secret_from_key,MAX_RECORD,SIGNAL,check_new_path)
from scripts.v51_raw_factor_snapshot import vectors
from scripts.v51_research_snapshot import enc
from scripts.v51_mops_daily_score import digest

class ContinuationSeed(unittest.TestCase):
    def fixture(self):
        dates=[(date.fromisoformat(SIGNAL)-timedelta(days=i)).isoformat() for i in range(239,-1,-1)]
        bars=[{"market":"twse","stock_id":"2330","trade_date":d,"open":10., "high":12.,"low":9.,"close":11.,"volume":100} for d in dates]
        last=list(vectors(bars))[-1]
        raw=[[d,100000,110000,100] for d in dates[-20:]]
        return dates,compact("twse","2330",Fraction(1),bars,raw,last),last
    def test_full_history_exact_vector(self):
        dates,r,last=self.fixture()
        self.assertEqual(replay_last(r,dates),last)
        r["technical"][0]=.2
        with self.assertRaisesRegex(ValueError,"SEED_VECTOR_PARITY"):
            replay_last(r,dates)
    def test_contiguity_and_raw20(self):
        dates,r,_=self.fixture()
        r["adjusted"][2][0]=r["adjusted"][1][0]
        with self.assertRaisesRegex(ValueError,"SEED_CONTIGUITY"):
            unpack(r,dates)
        dates,r,_=self.fixture()
        r["raw20"][-1][3]=101
        with self.assertRaisesRegex(ValueError,"SEED_RAW20_IDENTITY"):
            unpack(r,dates)
    def test_encrypted_readback_and_no_overwrite(self):
        dates,r,last=self.fixture()
        proof={"technical_extension_rows":1,"technical_extension_sha256":digest([last])}
        key=secret_from_key("01"*32)
        with tempfile.TemporaryDirectory() as t:
            p=Path(t)/"fixture.v51seed"
            raw=gzip.compress(enc(r),mtime=0)
            result=publish(p,key,dates,[raw],proof)
            self.assertEqual(readback(p,key,dates,proof),result)
            self.assertTrue(p.read_bytes().startswith(b"V51CONTINUATION-AESGCM-1\n"))
            with self.assertRaises(ValueError):
                publish(p,key,dates,[raw],proof)
            data=bytearray(p.read_bytes())
            data[-1]^=1
            p.write_bytes(data)
            with self.assertRaises(InvalidTag):
                readback(p,key,dates,proof)
    def test_bounds_and_prior(self):
        with self.assertRaisesRegex(ValueError,"SEED_COMPRESSED_BOUND"):
            unzip_record(gzip.compress(b"x"*(MAX_RECORD+1)))
        with self.assertRaisesRegex(ValueError,"SEED_REPLAY_DRIFT"):
            proof_for({})

    def test_new_path_missing_parent_and_existing_file(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)
            p=root/"new.v51seed"
            self.assertEqual(check_new_path(p),p)
            self.assertFalse(p.exists())
            p.write_bytes(b"original")
            with self.assertRaisesRegex(ValueError,"SEED_OUTPUT_PATH"):
                check_new_path(p)
            self.assertEqual(p.read_bytes(),b"original")
            with self.assertRaisesRegex(ValueError,"SEED_OUTPUT_PATH"):
                check_new_path(root/"missing"/"new.v51seed")

    def test_git_ancestor_and_wrong_suffix(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)
            with self.assertRaisesRegex(ValueError,"SEED_OUTPUT_PATH"):
                check_new_path(root/"new.json")
            (root/".git").mkdir()
            child=root/"private"
            child.mkdir()
            with self.assertRaisesRegex(ValueError,"SEED_OUTPUT_PATH"):
                check_new_path(child/"new.v51seed")

    def test_dangling_symlink_rejected(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)
            p=root/"new.v51seed"
            try:
                p.symlink_to(root/"missing")
            except (OSError,NotImplementedError):
                self.skipTest("Local symlink creation unavailable")
            self.assertFalse(p.exists())
            with self.assertRaisesRegex(ValueError,"SEED_OUTPUT_PATH"):
                check_new_path(p)
            self.assertTrue(p.is_symlink())
