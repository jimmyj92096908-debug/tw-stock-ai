import json
import unittest
from pathlib import Path
from src.kgi_trade_cost import trade_cost, round_trip


class KgiTradeCostTests(unittest.TestCase):
    def test_shared_vectors(self):
        path = Path(__file__).parent / "fixtures/kgi_trade_cost_vectors.json"
        for v in json.loads(path.read_text()):
            with self.subTest(v=v):
                kw = {k: x for k,x in v.items() if k not in ("fee","tax","cash")}
                result = trade_cost(**kw)
                self.assertEqual({k:result[k] for k in ("fee","tax","cash")},
                                 {k:v[k] for k in ("fee","tax","cash")})

    def test_round_trip(self):
        r = round_trip(buy_price=1000000,sell_price=1100000,shares=1000)
        self.assertEqual(r["net_profit"], 93700000)
        self.assertEqual(r["total_costs"],6300000)

    def test_invalid(self):
        for kw in (dict(product="bond_etf"),dict(discount_bps=0),dict(shares=True),
                   dict(product="stock_daytrade",trade_date="2027-12-31"),
                   dict(product="stock_daytrade",trade_date="2028-01-01",day_trade_verified=True),
                   dict(product="stock_daytrade",trade_date="2027-02-30",day_trade_verified=True)):
            with self.subTest(kw=kw), self.assertRaises(ValueError):
                trade_cost(**(dict(price=1000000,shares=1000,side="sell") | kw))
