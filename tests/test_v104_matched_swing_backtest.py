import unittest
from datetime import date,timedelta
from decimal import Decimal as D
from unittest.mock import patch
from scripts import v104_matched_swing_backtest as v
from scripts import v104_historical_swing_pilot as pilot

def fixture(n=140):
    c=[(date(2024,1,1)+timedelta(days=i)).isoformat() for i in range(n)]
    r=[{"date":d,"open":100,"high":101,"low":99,"close":100,"volume":1000,
        "assumed_fillable":True} for d in c]
    return c,r

def run(c,r,**kw):
    opts=dict(signal_date=c[19],end_date=c[-1],initial_stop=90,entry_cap=105,
              target=120,buy_cost=0,sell_cost=0,slippage=0)
    return v.compare(c,r,**(opts|kw))

class MatchedSwing(unittest.TestCase):
    def test_horizon_exit_dates(self):
        c,r=fixture()
        a=run(c,r)
        self.assertEqual(a["status"],"MATCHED_SCENARIO_COMPLETE")
        for h in v.HORIZONS:
            x=a["arms"]["hold"+str(h)]
            self.assertEqual(x["exit_date"],c[19+h])
            self.assertTrue(x["realized"])
            self.assertEqual(x["holding_sessions"],h)
    def test_runner_censored_not_realized(self):
        c,r=fixture()
        a=run(c,r)["arms"]["fixed_stop"]
        self.assertTrue(a["open_censored"])
        self.assertIsNone(a["exit_date"])
        self.assertIsNone(a["realized_net_return"])
        self.assertEqual(D(a["common_end_net_wealth_return"]),0)
    def test_common_mfe_after_exit(self):
        c,r=fixture()
        r[20]["high"]=120
        r[-1]["high"]=200
        a=run(c,r)
        self.assertEqual(D(a["common_mfe"]),1)
        x=a["arms"]["fixed_target"]
        self.assertEqual(x["exit_date"],c[20])
        self.assertEqual(D(x["common_mfe_capture_ratio"]),D(".2"))
    def test_fixed_horizon_stop_priority(self):
        c,r=fixture()
        r[21].update(open=80,high=81,low=79,close=80)
        a=run(c,r)
        self.assertEqual(a["arms"]["hold60"]["status"],"STOP_OPEN_GAP")
        self.assertEqual(D(a["arms"]["hold60"]["realized_net_return"]),D("-.2"))
    def test_cost_math(self):
        c,r=fixture()
        a=run(c,r,buy_cost=".001",sell_cost=".004",slippage=".001")
        x=D(a["arms"]["hold20"]["realized_net_return"])
        self.assertAlmostEqual(float(x),.999*.996/(1.001*1.001)-1)
        self.assertLess(D(a["arms"]["hold20"]["common_mfe_capture_ratio"]),0)
    def test_unknown_common_path_after_exit(self):
        c,r=fixture()
        r[20]["high"]=130
        del r[100]
        a=run(c,r)
        self.assertEqual(a["status"],"UNKNOWN_COMMON_PATH")
        self.assertEqual(a["unknown_date"],c[100])
        self.assertIsNone(a["common_mfe"])
    def test_unknown_horizon_fill(self):
        c,r=fixture()
        r[39]["assumed_fillable"]=False
        a=run(c,r)
        self.assertEqual(a["status"],"PARTIAL_UNKNOWN_ARM")
        self.assertIsNone(a["arms"]["hold20"]["realized_net_return"])
        self.assertEqual(v.summarize([a])["matched_count"],0)
    def test_entry_rejected_and_unknown(self):
        c,r=fixture()
        r[20]["assumed_fillable"]=False
        self.assertEqual(run(c,r)["status"],"UNKNOWN_ENTRY_FILL")
        r[20].update(open=106,close=106,high=107,low=105)
        self.assertEqual(run(c,r)["status"],"ENTRY_REJECTED_OPEN")
    def test_no_favorable_excursion(self):
        c,r=fixture()
        for x in r[20:]:
            x.update(high=100,low=99)
        a=run(c,r)
        self.assertEqual(D(a["common_mfe"]),0)
        self.assertIsNone(a["arms"]["hold20"]["common_mfe_capture_ratio"])
        self.assertEqual(v.summarize([a])["arms"]["hold20"]["capture_denominator_count"],0)
    def test_post_exit_continuation(self):
        c,r=fixture()
        r[40]["high"]=110
        a=run(c,r)["arms"]["hold20"]
        self.assertEqual(D(a["post_exit_high_vs_exit_price"]["5"]),D(".1"))
        self.assertIsNone(run(c,r)["arms"]["fixed_stop"]["post_exit_high_vs_exit_price"]["20"])
    def test_paired_summary_realized_only(self):
        c,r=fixture()
        a=run(c,r)
        s=v.summarize([a,{"status":"UNKNOWN_COMMON_PATH"}])
        self.assertEqual((s["candidate_count"],s["matched_count"]),(2,1))
        self.assertEqual(s["arms"]["fixed_stop"]["realized"],0)
        self.assertIsNone(s["arms"]["fixed_stop"]["realized_win_rate"])
        self.assertEqual(D(s["arms"]["hold20"]["mean_paired_delta_vs_hold20"]),0)
    def test_giveback_excludes_exit_day_high(self):
        c,r=fixture()
        r[20]["high"]=150
        r[21]["high"]=200
        a=run(c,r)
        self.assertEqual(D(a["arms"]["fixed_target"]["known_preexit_high_giveback_fraction"]),0)
        self.assertAlmostEqual(float(a["arms"]["percent10"]["known_preexit_high_giveback_fraction"]),1/3)
        self.assertIsNotNone(v.summarize([a])["arms"]["percent10"]["mean_known_preexit_high_giveback"])
    def test_invalid_geometry_and_window(self):
        c,r=fixture()
        with self.assertRaisesRegex(ValueError,"ENTRY_GEOMETRY"):
            run(c,r,entry_cap=121)
        with self.assertRaisesRegex(ValueError,"COMMON_WINDOW_TOO_SHORT"):
            run(c,r[:60],end_date=c[59])
        with self.assertRaisesRegex(ValueError,"MISSING_SIGNAL_HISTORY"):
            run(c,r[:5]+r[6:])
    def test_no_release(self):
        c,r=fixture()
        a=run(c,r)
        self.assertTrue(a["research_only"])
        self.assertFalse(a["fillability_verified"])
        self.assertFalse(a["trade_authorized"])
        self.assertEqual(a["model_release"],"BLOCKED")
    def test_pilot_anchors(self):
        c,_=fixture(550)
        a=pilot.anchors(c)
        self.assertEqual(a,[179,304])
        self.assertTrue(all(i+pilot.SEARCH-1+pilot.COMMON<len(c) for i in a))
    def test_pilot_scaled_bar(self):
        b=pilot.bar(("twse","2330","2024-01-01","1000000,1010000,990000,1000000,1234"))
        self.assertEqual(D(b["close"]),100)
        self.assertEqual(b["volume"],1234)
        self.assertTrue(b["assumed_fillable"])
    def test_pilot_first_signal_not_future_filtered(self):
        c,r=fixture(305)
        lookup={x["date"]:x for x in r}
        del lookup[c[200]]
        p={"status":"BREAKOUT_WATCH","trend":"BULLISH_ALIGNMENT","volume_evidence":{"status":"VOLUME_CONFIRMED_BREAKOUT_CANDIDATE"},
           "structural_stop":"90","reward_risk_entry_cap":"105","breakout_chase_cap":"104","lower_theoretical_target":"120"}
        with patch.object(pilot.wave,"analyze",return_value={"status":"BREAKOUT_CANDIDATE"}),patch.object(pilot.entry,"analyze",return_value=p):
            counts,found=pilot.scan(c,lookup,{c[210]})
        self.assertEqual(counts["selected_signals"],1)
        self.assertEqual(counts["signal_dates_checked"],1)
        self.assertEqual(found[0]["signal_date"],c[179])
        self.assertTrue(found[0]["observed_action_in_common_outcome_path"])
        self.assertEqual(found[0]["status"],"UNKNOWN_COMMON_PATH")

if __name__=="__main__":
    unittest.main()
