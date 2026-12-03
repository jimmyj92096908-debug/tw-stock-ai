import unittest
from datetime import date,timedelta
from scripts import v102_main_trend_regime_research as v

def evidence(**kw):
    f=dict.fromkeys(("support_close_broken","support_intraday_breached","prior_support_close_broken",
        "support_intact","higher_high_higher_low","fresh_high_breakout","trend_alignment",
        "bearish_alignment","above_ma60","market_leadership","relative_weakness","down_close",
        "volume_contraction","relative_volume_confirmed","high_volume_bearish","chip_warning",
        "initial_breakout","initial_volume_confirmed","vcp_like"),False)
    f.update(trend_alignment=True,higher_high_higher_low=True,above_ma60=True,
             support_intact=True,market_leadership=True)
    f.update(kw)
    return f

def fixture():
    c=[(date(2024,1,1)+timedelta(days=i)).isoformat() for i in range(150)]
    prices=[100+i//12*5+min(i%12,12-i%12)*2 for i in range(140)]
    r=[{"date":d,"open":p,"close":p,"high":p+1,"low":p-1,"volume":1000}
        for d,p in zip(c,prices)]
    refs=[{"market":"twse","kind":"market","code":"TAIEX","date":d,
           "observed_date":d,"close":100,"basis":"price_return","source":"synthetic"} for d in c[:140]]
    return c,r,refs

def run(c,r,refs=(),**kw):
    return v.analyze(c,r,as_of=r[-1]["date"],market="twse",stock_id="2330",benchmarks=refs,**kw)

class MainTrendRegime(unittest.TestCase):
    def test_three_valued(self):
        self.assertIsNone(v.all3(True,None))
        self.assertFalse(v.all3(False,None))
        self.assertTrue(v.any3(None,True))
        self.assertIsNone(v.any3(False,None))
    def test_continuation(self):
        self.assertEqual(v.classify(evidence()),"UPTREND_CONTINUATION_CANDIDATE")
    def test_pullback(self):
        self.assertEqual(v.classify(evidence(down_close=True,volume_contraction=True)),"NORMAL_PULLBACK_CANDIDATE")
        self.assertNotEqual(v.classify(evidence(down_close=True,volume_contraction=None)),"NORMAL_PULLBACK_CANDIDATE")
    def test_breakout(self):
        self.assertEqual(v.classify(evidence(fresh_high_breakout=True,relative_volume_confirmed=True)),"CONTINUATION_BREAKOUT_CANDIDATE")
    def test_risk_overrides(self):
        self.assertEqual(v.classify(evidence(support_close_broken=True,fresh_high_breakout=True)),"STRUCTURAL_REVERSAL_RISK")
        self.assertEqual(v.classify(evidence(support_intraday_breached=True)),"SUPPORT_BREACH_WARNING")
        self.assertEqual(v.classify(evidence(bearish_alignment=True)),"BEARISH_TREND_RISK")
        self.assertEqual(v.classify(evidence(prior_support_close_broken=True)),"STRUCTURE_REBUILD_REQUIRED")
    def test_deterioration(self):
        for k in ("high_volume_bearish","chip_warning","relative_weakness"):
            self.assertEqual(v.classify(evidence(**{k:True})),"UPTREND_DETERIORATION_WARNING")
    def test_unknown_leadership(self):
        self.assertEqual(v.classify(evidence(market_leadership=None)),"UPTREND_UNCONFIRMED")
        self.assertEqual(v.classify(evidence(trend_alignment=None,market_leadership=None)),"INSUFFICIENT_TREND_EVIDENCE")
    def test_early_breakout_and_contraction(self):
        f=evidence(trend_alignment=False,initial_breakout=True,initial_volume_confirmed=True)
        self.assertEqual(v.classify(f),"EARLY_BREAKOUT_CANDIDATE")
        f.update(chip_warning=True,vcp_like=True)
        self.assertEqual(v.classify(f),"CONTRACTION_WATCH")
    def test_integration_confirmed_support(self):
        c,r,refs=fixture()
        a=run(c,r,refs)
        self.assertTrue(a["evidence"]["higher_high_higher_low"])
        self.assertLess(a["previously_confirmed_support"]["confirmed_on"],a["as_of"])
        r[-1].update(open=90,close=90,high=91,low=89)
        b=run(c,r,refs)
        self.assertEqual(b["regime"],"STRUCTURAL_REVERSAL_RISK")
        self.assertEqual(a["previously_confirmed_support"],b["previously_confirmed_support"])
    def test_integration_missing_references(self):
        c,r,refs=fixture()
        a=run(c,r)
        self.assertIsNone(a["evidence"]["market_leadership"])
        self.assertIsNone(a["evidence"]["chip_warning"])
        self.assertIsNone(a["evidence"]["sector_leadership"])
        self.assertIsNone(a["probability"])
        self.assertFalse(a["trade_authorized"])
        self.assertEqual(a["model_release"],"BLOCKED")
    def test_late_reference(self):
        c,r,refs=fixture()
        refs[-1]["observed_date"]=c[-1]
        self.assertIsNone(run(c,r,refs)["evidence"]["market_leadership"])
    def test_prefix_invariance(self):
        c,r,refs=fixture()
        a=run(c,r[:-1],refs[:-1])
        r[-1].update(high=999,close=998)
        self.assertEqual(a,run(c,r[:-1],refs))
    def test_missing_session(self):
        c,r,refs=fixture()
        with self.assertRaisesRegex(ValueError,"MISSING_OR_EXTRA_SESSION"):
            run(c,r[:5]+r[6:],refs)
    def test_chip_lag_and_unknown_prior(self):
        c,r,refs=fixture()
        x={"market":"twse","stock_id":"2330","signal_date":c[139],"source_date":c[138]}
        x.update(dict.fromkeys(v.chip.FIELDS,0))
        self.assertIsNone(run(c,r,refs,current_chip=x)["evidence"]["chip_warning"])
        x["source_date"]=c[137]
        with self.assertRaisesRegex(ValueError,"OBSERVATION_IDENTITY_OR_LAG"):
            run(c,r,refs,current_chip=x)
    def test_short_history(self):
        c,r,refs=fixture()
        a=run(c,r[:1])
        self.assertEqual(a["regime"],"INSUFFICIENT_TREND_EVIDENCE")
        self.assertIsNone(a["previously_confirmed_support"])

if __name__=="__main__":
    unittest.main()
