import unittest
from fractions import Fraction
from scripts.v51_next_session_technical import volume_ratio,extended_bar,parse_actions,prior

class NextTechnical(unittest.TestCase):
    def setUp(self):
        self.b={"market":"twse","stock_id":"2330","open":10,"high":12,"low":9,"close":11,"volume":100000}
        self.sig="100000,120000,90000,110000,"
    def test_volume_witness(self):
        self.assertEqual(volume_ratio(self.sig+"100000",self.b),(1,"EXACT_SHARES"))
        self.assertEqual(volume_ratio(self.sig+"100",self.b),(1000,"EXACT_THOUSAND_RATIO"))
        self.assertEqual(volume_ratio(self.sig+"101",self.b),(None,"VOLUME_UNEXPLAINED"))
        self.assertEqual(volume_ratio(self.sig+"100000",dict(self.b,close=10)),(None,"OHLC_MISMATCH"))
    def test_extended_bar(self):
        r=extended_bar(self.b,1000,Fraction(2))
        self.assertEqual((r["open"],r["close"],r["volume"],r["trade_date"]),(20,22,100,"2026-11-30"))
        with self.assertRaisesRegex(ValueError,"INCREMENT_VOLUME"):
            extended_bar(dict(self.b,volume=100001),1000,Fraction(1))
    def test_no_match_not_coverage(self):
        import json
        raw=json.dumps({"stat":"很抱歉，沒有符合條件的資料!"}).encode()
        self.assertEqual(parse_actions("twse","ex",raw),(set(),"EXACT_NO_MATCH_NOT_COVERAGE"))
        with self.assertRaises(ValueError):
            parse_actions("tpex","ex",raw)
    def test_prior_guard(self):
        with self.assertRaisesRegex(ValueError,"PRIOR_INPUT_DRIFT"):
            prior({})
