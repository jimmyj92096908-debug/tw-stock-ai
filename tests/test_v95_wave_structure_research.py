import unittest
from decimal import Decimal
from scripts import v95_wave_structure_research as v

def bars(closes):
    return [{"date":f"2024-01-{i+1:02}","open":c,"close":c,"high":c+1,"low":c-1}
            for i,c in enumerate(closes)]

class WaveStructure(unittest.TestCase):
    def test_equal_moves(self):
        self.assertEqual(v.targets(80,100,100),{"equal_price":"120","equal_ratio":"125"})
    def test_distinct_breakout_price(self):
        self.assertEqual(v.targets(80,100,105),{"equal_price":"125","equal_ratio":"131.25"})
    def test_invalid_range(self):
        for args in ((0,100,100),(100,80,100),(80,80,100),(80,100,"NaN")):
            with self.assertRaises(ValueError):
                v.targets(*args)
    def test_confirmed_only(self):
        b=bars([90,80,90,100,94,88,95])
        a=v.analyze(b[:6],left=1,right=1)
        self.assertEqual(a["status"],"NO_CONFIRMED_SETUP")
        a=v.analyze(b,left=1,right=1)
        self.assertEqual(a["status"],"WAITING_BREAKOUT")
        self.assertEqual(a["pullback_low"]["confirmed_on"],"2024-01-07")
    def test_breakout_and_no_repeat(self):
        b=bars([90,80,90,100,94,88,95,104,106])
        a=v.analyze(b[:8],left=1,right=1)
        self.assertEqual(a["status"],"BREAKOUT_CANDIDATE")
        self.assertEqual(a["neckline"],"101")
        self.assertEqual(a["observed_close"],"104")
        self.assertEqual(a["theoretical_targets"]["equal_price"],"123")
        self.assertEqual(v.analyze(b,left=1,right=1)["status"],"ALREADY_BROKEN")
    def test_equal_close_not_breakout(self):
        a=v.analyze(bars([90,80,90,100,94,88,95,101]),left=1,right=1)
        self.assertEqual(a["status"],"WAITING_BREAKOUT")
    def test_ambiguous_bar_not_pivot(self):
        b=bars([90,91,92])
        b[1].update(high=110,low=70)
        self.assertEqual(v.pivots(v.validate(b),1,1),[])
    def test_equal_high_not_pivot(self):
        b=bars([90,100,100,90])
        self.assertFalse(any(p.kind=="high" for p in v.pivots(v.validate(b),1,1)))
    def test_invalidation(self):
        b=bars([90,80,90,100,94,88,95,104])
        b[-1]["low"]=86
        self.assertEqual(v.analyze(b,left=1,right=1)["status"],"INVALIDATED")
    def test_prefix_does_not_use_future(self):
        b=bars([90,80,90,100,94,88,95,104])
        frozen=v.analyze(b[:7],left=1,right=1)
        b[-1]["close"]=200
        self.assertEqual(v.analyze(b[:7],left=1,right=1),frozen)
    def test_bad_price_or_ohlc(self):
        b=bars([90])
        for value in ("NaN",0,True,"Infinity"):
            with self.assertRaises(ValueError):
                v.analyze([{**b[0],"close":value}])
        with self.assertRaisesRegex(ValueError,"OHLC"):
            v.analyze([{**b[0],"high":80}])
    def test_dates_and_parameters(self):
        b=bars([90,91])
        with self.assertRaisesRegex(ValueError,"DATE_ORDER"):
            v.analyze(b[::-1])
        with self.assertRaisesRegex(ValueError,"PIVOT_WINDOW"):
            v.analyze(b,left=0)
        with self.assertRaisesRegex(ValueError,"PRICE_BASIS"):
            v.analyze(b,price_basis="mixed")

if __name__=="__main__":
    unittest.main()
