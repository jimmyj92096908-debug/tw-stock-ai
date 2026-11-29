import unittest
from src.kgi_trade_cost import stock_break_even_2026, stock_tick_2026, round_trip


class BreakEvenTests(unittest.TestCase):
    def test_grid_boundaries(self):
        for p,t in [(99999,100),(100000,500),(500000,1000),
                    (1000000,5000),(5000000,10000),(10000000,50000)]:
            self.assertEqual(stock_tick_2026(p),t)

    def test_minimal_passing_tick(self):
        for buy,qty in [(1000000,1000),(10000,1),(99900,1),(499500,999),
                        (999000,1001),(4995000,2000),(9990000,1),(12000000,1000)]:
            with self.subTest(buy=buy,qty=qty):
                p=stock_break_even_2026(buy,qty)
                self.assertIsNotNone(p)
                self.assertEqual(p%stock_tick_2026(p),0)
                self.assertGreaterEqual(round_trip(buy_price=buy,sell_price=p,shares=qty)["net_profit"],0)
                prev=p-stock_tick_2026(p-1)
                self.assertLess(round_trip(buy_price=buy,sell_price=prev,shares=qty)["net_profit"],0)
        self.assertEqual(stock_break_even_2026(1000000,1000),1010000)
        self.assertEqual(stock_break_even_2026(10000,1),40000)
        self.assertIsNone(stock_break_even_2026(10**12,1000))

    def test_brute_force_small_positions(self):
        for buy in (100,10000,99900):
            for qty in (1,2,3,99):
                p=100
                while round_trip(buy_price=buy,sell_price=p,shares=qty)["net_profit"]<0:
                    p+=stock_tick_2026(p)
                self.assertEqual(stock_break_even_2026(buy,qty),p)
