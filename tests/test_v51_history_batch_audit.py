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

    def test_issuer_roster_and_many_dates(self):
        with tempfile.TemporaryDirectory() as root:
            write(root,1,[row(),row(trade_date="2025-01-06"),row(stock_id="1589")],selected={"twse":["2330","1589"],"tpex":[]})
            r=audit(root,1,roster_kind="issuer")
            self.assertEqual(r["status"],"V51_DIAGNOSTIC_COMPLETE")
            self.assertEqual(r["counts"]["digest_matched_batches"],1)
            self.assertEqual(r["markets"]["twse"]["observed_dates"],2)
            self.assertEqual(r["markets"]["twse"]["selected_issuers"],1)
            self.assertEqual(r["counts"]["excluded_roster_occurrences"],1)
            self.assertEqual(r["counts"]["excluded_rows"],1)
    def test_issuer_market_and_membership_mismatch(self):
        with tempfile.TemporaryDirectory() as root:
            write(root,1,[row(stock_id="2317"),row(market="tpex")],selected={"twse":["2330"],"tpex":[]})
            r=audit(root,1,roster_kind="issuer")
            self.assertEqual(r["row_errors"]["ROW_IDENTITY_OR_ROSTER"],2)
            self.assertEqual(r["markets"]["twse"]["selected_issuers_without_valid_candidate"],1)
            self.assertEqual(r["status"],"V51_DIAGNOSTIC_REVIEW_REQUIRED")
    def test_issuer_roster_duplicate_and_wrong_kind(self):
        with tempfile.TemporaryDirectory() as root:
            write(root,1,[row()],selected={"twse":["2330","2330"],"tpex":[]})
            self.assertEqual(audit(root,1,roster_kind="issuer")["batch_errors"]["DUPLICATE_ROSTER_ISSUER"],1)
            write(root,1,[row()],selected={"twse":[D],"tpex":[]})
            self.assertEqual(audit(root,1,roster_kind="issuer")["batch_errors"]["ISSUER_ROSTER_FORMAT"],1)
    def test_missing_batch_issuer_not_hidden_by_other_batch(self):
        with tempfile.TemporaryDirectory() as root:
            write(root,1,[row()],selected={"twse":["2330","2317"],"tpex":[]})
            write(root,2,[row(stock_id="2317")],selected={"twse":["2317"],"tpex":[]})
            r=audit(root,2,roster_kind="issuer")
            self.assertEqual(r["markets"]["twse"]["selected_issuers_without_valid_candidate"],0)
            self.assertEqual(r["counts"]["batch_roster_entries_without_valid_bar"],1)
            self.assertEqual(r["status"],"V51_DIAGNOSTIC_REVIEW_REQUIRED")

    def test_error_diagnostics_do_not_admit_bad_rows(self):
        with tempfile.TemporaryDirectory() as root:
            write(root,1,[row(trade_date="2021-11-22"),row(open="None"),row(stock_id="2317")],
                  selected={"twse":["2330","2317"],"tpex":[]})
            r=audit(root,1,roster_kind="issuer")
            self.assertEqual(r["outside_scope_iso_dates"],{"2021-11-22":1})
            self.assertEqual(r["bad_price_field_shapes"],{"open:missing_marker":1})
            self.assertEqual(r["markets"]["twse"]["unique_nonconflicting_candidates"],1)
