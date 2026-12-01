import unittest
from scripts.v51_tpex_scope_diagnostic import html_shape,json_shape,dates

class ScopeDiagnostic(unittest.TestCase):
    def test_html_dates_and_scope(self):
        raw=("<html><title>上櫃股票行情</title><h2>資料日期：115/11/26</h2>"
             "<script>2026/12/01</script><table><tr><th>代號</th><th>成交股數</th></tr>"
             "<tr><td>6488</td><td>123456</td></tr></table></html>").encode()
        s=html_shape(raw)
        self.assertEqual(s["visible_dates"],["115/11/26"])
        self.assertEqual(s["tables"],[{"rows":2,"headers":[["代號","成交股數"]]}])
        self.assertNotIn("123456",str(s))
    def test_nested_table_and_wrong_scope(self):
        s=html_shape("<h1>上櫃股票每日收盤行情(不含定價)</h1><table><tr><td><table><tr><th>成交仟股</th></tr></table></td></tr></table>".encode())
        self.assertEqual(s["unclosed_tables"],0)
        self.assertIn("不含定價",s["visible_scope_terms"])
    def test_json_shape_no_stock_values(self):
        s=json_shape('{"date":"20261126","tables":[{"title":"上櫃股票行情","fields":["代號","成交股數"],"data":[["6488","123456"]]}]}'.encode())
        self.assertEqual(s["tables"][0]["date_values"],{"date":"20261126"})
        self.assertEqual(s["tables"][1]["row_count"],1)
        self.assertNotIn("123456",str(s))
    def test_json_reject_non_object(self):
        with self.assertRaisesRegex(ValueError,"JSON_OBJECT_REQUIRED"):
            json_shape(b"[]")
