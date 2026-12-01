import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from scripts import v51_valuation_probe as p

class ValuationProbe(unittest.TestCase):
    def test_shape_date_and_no_stock_values(self):
        raw={"stat":"OK","date":"20261201","fields":["證券代號","本益比"],"data":[["2330","31.42"]]*500}
        r=p.inspect(json.dumps(raw).encode())
        self.assertTrue(r["date_status_and_minimum_rows_candidate"])
        self.assertEqual(r["root_table"]["row_widths"],[2])
        self.assertNotIn("31.42",json.dumps(r))
        raw["date"]="20261130"
        self.assertFalse(p.inspect(json.dumps(raw).encode())["date_status_and_minimum_rows_candidate"])

    def test_tpex_table_shape_and_no_match(self):
        raw={"stat":"ok","date":"20261201","tables":[{"fields":["代號","本益比"],"data":[["6488","10"]]*500}]}
        self.assertTrue(p.inspect(json.dumps(raw).encode())["date_status_and_minimum_rows_candidate"])
        self.assertFalse(p.inspect(b'{"stat":"no data"}')["date_status_and_minimum_rows_candidate"])

    def test_time_gate_prevents_network(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)
            with patch.object(p,"time_gate",return_value=False),patch.object(p,"request") as fetch:
                with self.assertRaisesRegex(ValueError,"VALUATION_TIME_GATE"):
                    p.probe(root,root/"report.json")
                fetch.assert_not_called()

    def test_two_receipts_and_no_admission(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)
            with patch.object(p,"time_gate",return_value=True),patch.object(p.time,"sleep") as sleep,patch.object(p,"request",return_value=b'{"stat":"no data"}') as fetch:
                r=p.probe(root,root/"report.json")
                self.assertEqual(fetch.call_count,2)
                sleep.assert_called_once_with(20)
                self.assertEqual(r["valuation_rows_admitted"],0)
                self.assertEqual(r["http_request_attempts"],2)
                self.assertTrue((root/"report"/"twse-valuation.response.json").is_file())
                self.assertTrue((root/"report"/"tpex-valuation.response.json").is_file())
