import gzip
import json
from pathlib import Path
import tempfile
import unittest
from scripts.v51_history_batch_audit import audit,digest,day

D="2025-01-03"
def row(**kw):
    return dict(dict(market="twse",stock_id="2330",trade_date=D,open="100",high="105",low="98",close="103",volume=100000,turnover="10000000",transactions=100,price_change="3",source="TWSE_MI_INDEX_ALLBUT0999"),**kw)
def write(root,n,rows,**kw):
    obj=dict(dict(batch=n,research_only=True,rows=rows,rows_sha256=digest(rows,(True,True,True)),selected={"twse":[D],"tpex":[]}),**kw)
    with gzip.open(Path(root)/f"v51-history-batch-{n}.raw.json.gz","wt",encoding="utf-8") as f:
        json.dump(obj,f)
class V51Audit(unittest.TestCase):
    def test_duplicate_equivalent_decimal_and_exclusion(self):
        with tempfile.TemporaryDirectory() as root:
            write(root,1,[row(),row(stock_id="0050")])
            write(root,2,[row(close="103.0000")])
            r=audit(root,2)
            self.assertEqual(r["counts"]["digest_matched_batches"],2)
            self.assertEqual(r["counts"]["duplicate_occurrences"],1)
            self.assertEqual(r["counts"]["excluded_rows"],1)
            self.assertEqual(r["markets"]["twse"]["unique_nonconflicting_candidates"],1)
            self.assertFalse(r["producer_hash_recipe_verified"])
            self.assertEqual(r["approved_training_rows"],0)
    def test_conflict_sticky(self):
        with tempfile.TemporaryDirectory() as root:
            write(root,1,[row()])
            write(root,2,[row(close="104"),row()])
            r=audit(root,2)
            self.assertEqual(r["markets"]["twse"]["unique_nonconflicting_candidates"],0)
            self.assertEqual(r["markets"]["twse"]["quarantined_conflicting_keys"],1)
    def test_bad_digest_missing_batch(self):
        with tempfile.TemporaryDirectory() as root:
            write(root,1,[row()],rows_sha256="0"*64)
            r=audit(root,2)
            self.assertEqual(r["counts"]["blocked_batches"],2)
            self.assertEqual(r["markets"]["twse"]["unique_nonconflicting_candidates"],0)
            self.assertEqual(r["status"],"V51_DIAGNOSTIC_REVIEW_REQUIRED")
    def test_bad_roster_and_bar(self):
        with tempfile.TemporaryDirectory() as root:
            write(root,1,[row(trade_date="2025-01-06"),row(close="106"),row(stock_id="2317")])
            r=audit(root,1)
            self.assertEqual(r["row_errors"]["ROW_IDENTITY_OR_ROSTER"],1)
            self.assertEqual(r["row_errors"]["OHLCV_RANGE"],1)
            self.assertEqual(r["markets"]["twse"]["unique_nonconflicting_candidates"],1)
            self.assertEqual(r["status"],"V51_DIAGNOSTIC_REVIEW_REQUIRED")

    def test_legacy_roster_and_row_formats_preserve_original_hash(self):
        with tempfile.TemporaryDirectory() as root:
            write(root,1,[row(trade_date="2025-01-03 00:00:00")],selected={"twse":["20250103"],"tpex":[]})
            write(root,2,[row(trade_date="114/1/3")],selected={"twse":["2025/01/03"],"tpex":[]})
            r=audit(root,2)
            self.assertEqual(r["status"],"V51_DIAGNOSTIC_COMPLETE")
            self.assertEqual(r["counts"]["digest_matched_batches"],2)
            self.assertEqual(r["markets"]["twse"]["unique_nonconflicting_candidates"],1)
            self.assertEqual(r["date_format_shapes"]["roster:twse:########"],1)
    def test_invalid_and_ambiguous_dates_block(self):
        for raw in ("01/03/2025","2025-02-30","2025-01-03T13:30:00","2025-01-03T00:00:00Z","2020-01-03"):
            with self.subTest(raw=raw):
                with self.assertRaises(ValueError):
                    day(raw)
        with tempfile.TemporaryDirectory() as root:
            write(root,1,[row()],selected={"twse":["20250103","2025-01-03"],"tpex":[]})
            r=audit(root,1)
            self.assertEqual(r["batch_errors"]["DUPLICATE_ROSTER_DATE"],1)
    def test_unrecognized_roster_reports_shape_without_source_string(self):
        with tempfile.TemporaryDirectory() as root:
            write(root,1,[row()],selected={"twse":["unknown_private_label"],"tpex":[]})
            r=audit(root,1)
            self.assertEqual(r["batch_errors"]["DATE_FORMAT"],1)
            self.assertEqual(r["date_format_shapes"]["row:####-##-##"],1)
            self.assertNotIn("unknown_private_label",str(r))
