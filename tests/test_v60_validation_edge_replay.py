import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from scripts import v60_validation_edge_replay as edge


class EdgeEvidenceTests(unittest.TestCase):
    def tpex_fixture(self):
        fields = ["代號", "成交股數", " 成交筆數 ", "成交金額(元)", "最後成交價"]
        table = {"title": "盤中零股每日收盤行情", "date": "20250714", "totalCount": 2,
                 "fields": fields, "data": [["5460", "433", "20", "5,837", "13.60"],
                                             ["8906", "0", "0", "0", "0.00"]]}
        return {"stat": "ok", "date": "20250714", "tables": [table]}

    def test_rejects_other_session_wrong_date_and_duplicate_codes(self):
        payload = self.tpex_fixture()
        raw = json.dumps(payload).encode()
        for day, session in [("2025-07-15", "intraday"), ("2025-07-14", "after-hours")]:
            with self.subTest(day=day, session=session):
                with self.assertRaisesRegex(ValueError, "TPEX_ODD_TABLE_IDENTITY"):
                    edge.odd_lot_table(raw, day, session)
        table = payload["tables"][0]
        table["data"][1][0] = table["data"][0][0]
        with self.assertRaisesRegex(ValueError, "EDGE_DUPLICATE_SECURITY"):
            edge.odd_lot_table(json.dumps(payload).encode(), "2025-07-14", "intraday")

    def test_even_matching_body_pin_rejects_receipt_for_different_query(self):
        raw = json.dumps(self.tpex_fixture()).encode()
        stem = "tpex-intraday-2025-07-14"
        pin = edge.digest(raw)
        receipt = {"source": edge.TPEX_BASE + "oddQuote", "date": "2025-07-14", "raw_sha256": pin,
                   "params": {"date": "2025/07/15", "response": "json"}}
        with tempfile.TemporaryDirectory() as path, patch.dict(edge.BODY_PINS, {stem: pin}):
            root = Path(path)
            (root / (stem + ".response.json")).write_bytes(raw)
            (root / (stem + ".receipt.json")).write_text(json.dumps(receipt), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "ODD_LOT_RECEIPT_IDENTITY"):
                edge.tpex_odd_lot(root, "2025-07-14", "intraday")

    def test_odd_lot_fill_does_not_create_regular_lot_price(self):
        rows = edge.odd_lot_table(json.dumps(self.tpex_fixture()).encode(), "2025-07-14", "intraday")
        daily = {"status": "DAILY_ZERO_TOTALS_NO_OHLC", "reported_shares": 0}
        first = edge.trade_observation((rows, {}), "5460")
        later = edge.trade_observation(({"5460": ["6", "4", "82", "13.60"]}, {}), "5460")
        self.assertEqual(edge.reconcile_trade_counts(24, (first, later)),
                         "ODD_LOT_REPORTED_COUNTS_MATCH_AGGREGATE")
        self.assertEqual(edge.reconcile_trade_counts(25, (first, later)),
                         "AGGREGATE_COUNTS_NOT_EXPLAINED_BY_CHECKED_ODD_LOTS")
        self.assertEqual(edge.edge_status(daily, (first, later)),
                         "ODD_LOT_TRADES_CONFIRMED_REGULAR_LOT_BAR_UNAVAILABLE")

    def test_zero_and_absent_rows_have_distinct_meaning(self):
        rows = edge.odd_lot_table(json.dumps(self.tpex_fixture()).encode(), "2025-07-14", "intraday")
        daily = {"status": "DAILY_ZERO_TOTALS_NO_OHLC", "reported_shares": 0}
        zero = edge.trade_observation((rows, {}), "8906")
        absent = edge.trade_observation((rows, {}), "1234")
        self.assertEqual(edge.edge_status(daily, (zero, zero)),
                         "ZERO_TOTALS_IN_CHECKED_SESSIONS_CAUSE_UNRESOLVED")
        self.assertEqual(edge.edge_status(daily, (zero, absent)),
                         "CHECKED_SOURCES_DO_NOT_ESTABLISH_TRADES_OR_HALT")
        self.assertEqual(edge.reconcile_trade_counts(0, (zero, absent)), "NOT_COMPARABLE")

    def test_twse_requires_matching_shares_count_and_turnover(self):
        trade = edge.trade_observation(({"2115": ["96", "1", "2,803", "29.20"]}, {}), "2115")
        zero = edge.trade_observation(({"2115": ["0", "0", "0", "--"]}, {}), "2115")
        totals = dict(zip(edge.TRADE_TOTALS, (96, 1, 2803), strict=True))
        self.assertTrue(edge.twse_totals_match(totals, totals, (trade, zero)))
        other = {**totals, "reported_turnover_ntd": 2804}
        self.assertFalse(edge.twse_totals_match(totals, other, (trade, zero)))
