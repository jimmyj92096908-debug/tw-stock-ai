import json
import unittest
from unittest.mock import patch
from scripts.v51_tpex_daily_quotes_bridge import select_table,parse_full_json,params,FIELDS

class DailyQuotesBridge(unittest.TestCase):
    def fixture(self):
        return {"date":"20261127","stat":"ok","tables":[
            {"title":"上櫃股票行情","date":"115/11/27","fields":list(FIELDS),
             "data":[["6488"]+["1"]*18]},
            {"title":"管理股票","fields":list(FIELDS),"data":[["9999"]+["1"]*18]}]}
    def encoded(self,o):
        return json.dumps(o).encode()
    def test_exact_dates_and_management_exclusion(self):
        o=self.fixture()
        t=select_table(self.encoded(o),"2026-11-27")
        self.assertEqual(t["data"][0][0],"6488")
        self.assertEqual(params("2026-11-27"),{"date":"2026/11/27","response":"json"})
        for k,v in (("date","20261130"),("stat","error")):
            with self.assertRaises(ValueError):
                select_table(self.encoded(dict(o,**{k:v})),"2026-11-27")
        o["tables"][0]["date"]="115/11/30"
        with self.assertRaisesRegex(ValueError,"TABLE_DATE"):
            select_table(self.encoded(o),"2026-11-27")
    def test_duplicate_table_and_field_drift(self):
        o=self.fixture()
        o["tables"].append(o["tables"][0])
        with self.assertRaisesRegex(ValueError,"TITLE"):
            select_table(self.encoded(o),"2026-11-27")
        o=self.fixture()
        o["tables"][0]["fields"][8]="成交張數"
        with self.assertRaisesRegex(ValueError,"FIELDS"):
            select_table(self.encoded(o),"2026-11-27")
    def test_bad_row_width(self):
        o=self.fixture()
        o["tables"][0]["data"].append(["6488"])
        with self.assertRaisesRegex(ValueError,"ROW_WIDTH"):
            select_table(self.encoded(o),"2026-11-27")
    def test_positive_four_digit_filter_and_table_binding(self):
        o=self.fixture()
        rows=[{"stock_id":str(i),"volume":1} for i in range(2000,2500)]
        rows += [{"stock_id":"1589","volume":1},{"stock_id":"1808","volume":1},
                 {"stock_id":"0123","volume":1},{"stock_id":"6488","volume":0}]
        with patch("scripts.v51_tpex_daily_quotes_bridge.parse_day",return_value={"bars":rows}) as p:
            self.assertEqual(len(parse_full_json(self.encoded(o),"2026-11-27")),500)
            self.assertEqual(p.call_args.args[0]["tables"],[o["tables"][0]])
