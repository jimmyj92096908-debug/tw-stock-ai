import tempfile
import unittest
from pathlib import Path
from datetime import date, datetime, timezone
from decimal import Decimal

from scripts.twse_archive_backtest_input_audit import audit_rows, audit_local
from scripts.twse_local_encrypted_archive import encrypt_rows
from scripts.twse_lossless_archive_feasibility import SOURCE

DAY = date(2026, 11, 20)
KEY = "23"*32

def row(**patch):
    return dict({"market":"twse", "stock_id":"2330", "trade_date":DAY,
        "open":Decimal("100"), "high":Decimal("105"), "low":Decimal("98"),
        "close":Decimal("103"), "volume":100000, "turnover":Decimal("10000000"),
        "price_change":Decimal("3"), "transactions":100,
        "source":SOURCE,"retrieved_at":datetime(2026,11,21,tzinfo=timezone.utc)}, **patch)

class ArchiveBacktestAudit(unittest.TestCase):
    def test_raw_quality_does_not_promote_evidence(self):
        r = audit_rows([[row(), row(stock_id="2317", close=Decimal("106")),
            row(stock_id="2454", open=Decimal("100.00001")),
            row(stock_id="1589"), row(stock_id="1101",volume=0)]])
        self.assertEqual(r["valid_exact_ohlcv"],2)
        self.assertEqual(r["invalid_ohlcv"],1)
        self.assertEqual(r["unsupported_price_precision"],1)
        self.assertEqual(r["excluded_rows"],1)
        self.assertEqual(r["zero_volume"],1)
        self.assertEqual(r["retrieved_after_trade_date"],2)
        self.assertFalse(r["historical_point_in_time_verified"])
        self.assertEqual(r["approved_execution_rows"],0)
        self.assertEqual(r["model_release"],"BLOCKED")
    def test_duplicate_and_conflicting_overlap(self):
        r = audit_rows([[row()],[row(),row(close=Decimal("104"))]])
        self.assertEqual(r["duplicate_primary_keys"],2)
        self.assertEqual(r["conflicting_primary_keys"],1)
        self.assertEqual(r["observed_unique_keys"],1)
    def test_real_encrypted_fixture_authentication_and_fail_closed(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)
            self.assertEqual(audit_local(root,hex_key=KEY)["status"],"NO_ARCHIVES_FOUND")
            p=root/"sample.twseenc"
            encrypt_rows([row()],p,start=DAY,end=DAY,hex_key=KEY)
            self.assertEqual(audit_local(root,hex_key="")["status"],"KEY_REQUIRED")
            r=audit_local(root,hex_key=KEY)
            self.assertEqual(r["authenticated_archives"],1)
            self.assertEqual(r["valid_exact_ohlcv"],1)
            self.assertEqual(r["status"],"BOUNDED_SOURCE_AUDIT_COMPLETE")
            self.assertEqual(audit_local(root,hex_key="12"*32)["authenticated_archives"],0)
            damaged=root/"tampered.twseenc"
            raw=p.read_bytes()
            damaged.write_bytes(raw[:-1]+bytes([raw[-1]^1]))
            r=audit_local(root,hex_key=KEY)
            self.assertEqual(r["status"],"PARTIAL_SOURCE_AUDIT")
            self.assertEqual(r["archive_errors"],1)
            self.assertEqual(r["rows"],1)
            self.assertNotIn(str(root),str(r))
