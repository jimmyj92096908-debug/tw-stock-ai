import unittest
from unittest.mock import Mock
from src.send_line_report import load_market_breadth,format_market_breadth

class MarketBreadthTests(unittest.TestCase):
    def test_counts_and_missing(self):
        r=dict(market="twse",trade_date="2026-11-19",eligible=10,priced=8,up=3,down=2,flat=1)
        text=" ".join(format_market_breadth([r]))
        self.assertIn("未知 2",text)
        self.assertIn("部分市場",text)
        self.assertIn("未通過",format_market_breadth([dict(r,up=9)])[0])
        self.assertIn("尚無",format_market_breadth([])[0])
    def test_query(self):
        cur=Mock()
        cur.fetchall.return_value=[]
        self.assertEqual(load_market_breadth(cur),[])
        self.assertIn("official_current_listed",cur.execute.call_args.args[0])
