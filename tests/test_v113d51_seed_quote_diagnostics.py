from copy import deepcopy
import unittest
from scripts import v113d51_seed_quote_diagnostics as d

def fixture():
    item={"market":"twse","stock_id":"2330","scale":["3","2"],
        "adjusted":[[d.DAY,15.,16.5,13.5,15.75,100]],
        "raw20":[[d.DAY,100000,105000,100]]}
    bar={"market":"twse","stock_id":"2330","open":10.,"high":11.,"low":9.,"close":10.5,"volume":100}
    return item,bar

class QuoteDiagnostics(unittest.TestCase):
    def test_exact_scaled_prices(self):
        item,bar=fixture()
        self.assertEqual(d.differences(item,bar),[])
    def test_actual_volume_and_price_change(self):
        item,bar=fixture()
        self.assertEqual(d.differences(item,{**bar,"volume":101}),["volume","raw_volume"])
        self.assertEqual(d.differences(item,{**bar,"close":10.6}),["close","raw_close"])
    def test_no_float_tolerance(self):
        item,bar=fixture()
        item["adjusted"][-1][1]+=1e-12
        self.assertEqual(d.differences(item,bar),["open"])
    def test_missing_invalid_identity(self):
        item,bar=fixture()
        self.assertEqual(d.differences(item,None),["missing_or_scope_mismatch"])
        self.assertEqual(d.differences(item,{**bar,"volume":0}),["invalid_quote"])
        with self.assertRaisesRegex(ValueError,"QUOTE_IDENTITY"):
            d.differences(item,{**bar,"stock_id":"2331"})
    def test_original_and_recovered_distinguished(self):
        item,bar=fixture();key=("twse","2330")
        old={("twse","quote"):{key:bar}}
        new={"prices":{("twse","quote"):{key:{**bar,"volume":101}}},"affected":set()}
        counts,detail=d.diagnose([item],old,new)
        self.assertEqual(counts["twse"]["original_exact"],1)
        self.assertEqual(counts["twse"]["recovered_mismatch"],1)
        self.assertEqual(counts["twse"]["original_exact_recovered_mismatch"],1)
        self.assertEqual(detail,[{"market":"twse","stock_id":"2330","original_differences":[],
            "recovered_differences":["volume","raw_volume"],"observed_action":False}])

if __name__=="__main__":unittest.main()
