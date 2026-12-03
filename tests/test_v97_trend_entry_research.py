import unittest
from datetime import date,timedelta
from decimal import Decimal as D
from scripts import v97_trend_entry_research as v

def rows(closes):
    return [{"date":(date(2024,1,1)+timedelta(days=i)).isoformat(),
             "open":c,"close":c,"high":c+1,"low":c-1,"volume":100}
            for i,c in enumerate(closes)]

def setup():
    return rows([85]*65+[90,80,90,100,98,96,97,103])

class TrendEntry(unittest.TestCase):
    def test_ma_and_slopes(self):
        a=v.analyze(rows(list(range(60,125))))
        self.assertEqual(D(a["ma"]["5"]),D(122))
        self.assertEqual(D(a["ma"]["20"]),D("114.5"))
        self.assertEqual(D(a["ma"]["60"]),D("94.5"))
        self.assertEqual(a["trend"],"BULLISH_ALIGNMENT")
        self.assertGreater(D(a["slope_5_sessions"]["60"]),0)
    def test_warmup_and_empty(self):
        self.assertEqual(v.analyze([])["status"],"INSUFFICIENT_TREND_HISTORY")
        a=v.analyze(rows([100]*60))
        self.assertIsNone(a["slope_5_sessions"]["60"])
        self.assertEqual(a["status"],"INSUFFICIENT_TREND_HISTORY")
    def test_atr_gap(self):
        b=v.wave.validate(rows([100]*14+[110]))
        self.assertEqual(v.atr(b),D(37)/14)
    def test_gap_partial_and_full_fill(self):
        a=rows([100,110,106])
        g=v.gaps(v.wave.validate(a))
        self.assertEqual(g,[
            {"date":a[1]["date"],"kind":"up","lower":"101","upper":"105"},
            {"date":a[2]["date"],"kind":"down","lower":"107","upper":"109"}])
        a.append(rows([100])[0]|{"date":"2024-01-04"})
        self.assertFalse(any(x["kind"]=="up" for x in v.gaps(v.wave.validate(a))))
    def test_down_gap_remnant(self):
        a=rows([110,100,104])
        self.assertEqual(v.gaps(v.wave.validate(a)),[
            {"date":a[1]["date"],"kind":"down","lower":"105","upper":"109"},
            {"date":a[2]["date"],"kind":"up","lower":"101","upper":"103"}])
    def test_entry_cap(self):
        self.assertEqual(v.entry_geometry(90,120),D(100))
        with self.assertRaisesRegex(ValueError,"ENTRY_GEOMETRY"):
            v.entry_geometry(100,99)
    def test_breakout_geometry(self):
        a=v.analyze(setup(),left=1,right=1)
        self.assertEqual(a["status"],"BREAKOUT_WATCH")
        self.assertEqual(D(a["structural_stop"]),D(95))
        self.assertEqual(D(a["neckline"]),D(101))
        self.assertGreaterEqual(D(a["observed_gross_reward_risk"]),2)
        self.assertGreaterEqual(D(a["breakout_chase_cap"]),103)
    def test_pullback_geometry(self):
        a=v.analyze(setup()[:-1],left=1,right=1)
        self.assertEqual(a["status"],"PULLBACK_WATCH")
    def test_reject_chase(self):
        a=setup()
        a[-1].update(open=115,close=115,high=116,low=114)
        self.assertEqual(v.analyze(a,left=1,right=1)["status"],"ENTRY_GEOMETRY_REJECTED")
    def test_volume_level_excludes_current_from_mean(self):
        a=rows([100]*65)
        a[-1]["volume"]=200
        r=v.analyze(a)
        self.assertEqual(r["high_volume_dates"],[a[-1]["date"]])
        self.assertTrue(any(x["kind"]=="high_volume_low" for x in r["levels"]))
        a[-2]["volume"]=None
        self.assertEqual(v.analyze(a)["high_volume_dates"],[])
    def test_overextension(self):
        a=rows([100]*64+[125])
        self.assertTrue(v.analyze(a)["ma5_overextended"])
    def test_prefix_invariance_and_flags(self):
        a=setup()
        r=v.analyze(a[:-1],left=1,right=1)
        a[-1].update(open=200,close=200,high=201,low=199)
        self.assertEqual(v.analyze(a[:-1],left=1,right=1),r)
        self.assertFalse(r["trade_authorized"])
        self.assertFalse(r["calendar_continuity_verified"])
        self.assertEqual(r["model_release"],"BLOCKED")

if __name__=="__main__":
    unittest.main()
