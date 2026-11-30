import sqlite3
from pathlib import Path
from tempfile import TemporaryDirectory
from datetime import date
import unittest
from scripts.v51_archive_reconcile import reconcile
from scripts.twse_local_encrypted_archive import encrypt_rows
from tests.test_twse_archive_backtest_input_audit import row, KEY, DAY
from decimal import Decimal

class Reconcile(unittest.TestCase):
    def test_archive_union_conflict_and_roster(self):
        with TemporaryDirectory() as root, sqlite3.connect(":memory:") as db:
            db.execute("CREATE TABLE bars(m TEXT,s TEXT,d TEXT,signature TEXT,conflict INT,PRIMARY KEY(m,s,d))")
            sig="1000000,1050000,980000,1030000,100000"
            for code in ("2330","2317"):
                db.execute("INSERT INTO bars VALUES(?,?,?,?,0)",("twse",code,DAY.isoformat(),sig))
            fixture=sorted([row(),row(stock_id="2317",close=Decimal("104")),row(stock_id="2454"),row(stock_id="1101")],
                           key=lambda r:(r["trade_date"],r["stock_id"]))
            encrypt_rows(fixture,
                Path(root)/"fixture.twseenc",start=DAY,end=DAY,hex_key=KEY)
            r=reconcile(db,root,KEY,{"2330","2317","2454"},expected_archives=1)
            self.assertEqual(r["counts"]["matching_overlap_keys"],1)
            self.assertEqual(r["counts"]["different_ohlcv_overlap_keys"],1)
            self.assertEqual(r["counts"]["archive_only_nonconflicting_keys"],1)
            self.assertEqual(r["counts"]["outside_v51_issuer_roster"],1)
            self.assertEqual(r["combined_markets"]["twse"]["unique_nonconflicting_candidates"],2)
            self.assertEqual(r["status"],"ARCHIVE_OVERLAP_REVIEW_REQUIRED")
    def test_missing_archives_block(self):
        with TemporaryDirectory() as root, sqlite3.connect(":memory:") as db:
            self.assertEqual(reconcile(db,root,KEY,set())["status"],"ARCHIVE_COUNT_REVIEW")

    def test_nested_archive_roots_count_and_reconcile(self):
        with TemporaryDirectory() as root, sqlite3.connect(":memory:") as db:
            db.execute("CREATE TABLE bars(m TEXT,s TEXT,d TEXT,signature TEXT,conflict INT,PRIMARY KEY(m,s,d))")
            for folder,code in (("early","2330"),("later","2317")):
                sub=Path(root)/folder
                sub.mkdir()
                encrypt_rows([row(stock_id=code)],sub/"slice.twseenc",start=DAY,end=DAY,hex_key=KEY)
            r=reconcile(db,root,KEY,{"2330","2317"},expected_archives=2)
            self.assertEqual(r["counts"]["archives_found"],2)
            self.assertEqual(r["counts"]["authenticated_archives"],2)
            self.assertEqual(r["combined_markets"]["twse"]["unique_nonconflicting_candidates"],2)
            self.assertEqual(r["status"],"ARCHIVE_OVERLAP_DIAGNOSTIC_COMPLETE")
