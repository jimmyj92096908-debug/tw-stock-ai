from datetime import date,datetime,timedelta
from decimal import Decimal
from unittest.mock import patch
import unittest
from scripts import v112g_daily_intraday_fusion as g
from tests.test_v112d_breakout_risk_monitor import ready,tick,bars,PREV,DAY
from tests.test_v112c_intraday_stream_bridge import START
from tests.test_v112e_cross_session_protection import CAL,I,row,at

f=g.f
LIMITS=f.Limits(".3",".7",".03")
POS=f.Position("2330",100,9000,95)

class Fusion(unittest.TestCase):
    def test_confirmed_breakout_cap_and_date_exact_score(self):
        x=ready()
        bars(x,[99,102,103])
        now=tick(x,911,4,104)
        scores={("twse","2330",PREV):.012,("twse","2330",DAY):.5}
        r=g.fusion(x,[],100000,[],LIMITS,now,entry_cap=105,research_scores=scores)
        self.assertEqual(r["status"],"BREAKOUT_OBSERVATION_UNVERIFIED")
        self.assertEqual(r["retrospective_base15_score"],.012)
        self.assertFalse(r["research_score_used_for_decision"])
        self.assertFalse(r["trade_authorized"])
        self.assertIsNone(g.fusion(x,[],100000,[],LIMITS,now,research_scores={
            ("twse","2330",DAY):.5})["retrospective_base15_score"])
        self.assertEqual(g.fusion(x,[],100000,[],LIMITS,now)["status"],"BREAKOUT_CAP_UNAVAILABLE")
        self.assertEqual(g.fusion(x,[],100000,[],LIMITS,now,entry_cap=103)["status"],"ABOVE_ENTRY_CAP")
        now=tick(x,912,5,99)
        self.assertEqual(g.fusion(x,[],100000,[],LIMITS,now,entry_cap=105)["status"],"BREAKOUT_RETEST_OBSERVATION")

    def test_holding_stop_overrides_stale_and_recovery(self):
        x=ready(holding=True,stop=95)
        tick(x,1,1,90)
        now=tick(x,2,2,105)
        for t in (now,now+timedelta(seconds=15)):
            r=g.fusion(x,[POS],70000,[],LIMITS,t)
            self.assertEqual(r["status"],"STOP_REVIEW_REQUIRED")
            self.assertEqual(r["orders_submitted"],0)
        self.assertIsNone(r["portfolio"]["equity"])

    def test_missing_other_mark_blocks_breakout(self):
        x=ready()
        bars(x,[99,102,103])
        now=tick(x,911,4,104)
        r=g.fusion(x,[f.Position("2317",100,9000,95)],70000,[],LIMITS,now,entry_cap=105)
        self.assertEqual(r["status"],"PORTFOLIO_REVIEW_REQUIRED")
        self.assertIsNone(r["portfolio"]["equity"])
        x.interrupt()
        self.assertEqual(g.fusion(x,[],100000,[],LIMITS,now)["status"],"MARKET_OBSERVATION_UNAVAILABLE")

    def test_monitor_position_and_time_scope(self):
        x=ready(holding=True,stop=95)
        now=tick(x,1,1,100)
        with self.assertRaisesRegex(ValueError,"PLAN_POSITION_PARITY"):
            g.fusion(x,[],100000,[],LIMITS,now)
        with self.assertRaisesRegex(ValueError,"PLAN_POSITION_PARITY"):
            g.fusion(x,[f.Position("2330",100,9000,96)],100000,[],LIMITS,now)
        with self.assertRaisesRegex(ValueError,"MONITOR_MARK_OVERRIDE"):
            g.fusion(x,[POS],100000,[f.from_monitor(x,now)],LIMITS,now)
        with self.assertRaisesRegex(ValueError,"OBSERVATION_TIME"):
            g.fusion(x,[POS],100000,[],LIMITS,START)
        self.assertEqual(g.fusion(x,[POS],100000,[],LIMITS,now)["status"],"HOLDING_OBSERVATION")

    def test_daily_geometry_prefix_and_availability(self):
        history=[row(j) for j in range(I)]
        z={"wave_status":"WAITING_BREAKOUT","trend":"BULLISH_ALIGNMENT","status":"PULLBACK_WATCH",
            "breakout_zone":["102","107"],"neckline":"102","structural_stop":"90"}
        with patch.object(g.e.trail.trend,"analyze",return_value=z) as m:
            plan,cap=g.daily_watch(CAL,history,CAL[I],at(I-1),at(I,8),comparable_basis_declared=True)
            self.assertEqual(plan.reference_date,CAL[I-1])
            self.assertEqual(cap,Decimal(107))
            self.assertEqual(m.call_args.args[0],history)
            with self.assertRaisesRegex(ValueError,"PREOPEN_AVAILABILITY"):
                g.daily_watch(CAL,history,CAL[I],at(I-1),at(I,9),comparable_basis_declared=True)
            with self.assertRaisesRegex(ValueError,"HISTORY_SCOPE"):
                g.daily_watch(CAL,history[1:]+[row(I)],CAL[I],at(I-1),at(I,8),comparable_basis_declared=True)
            with self.assertRaisesRegex(ValueError,"PRICE_BASIS_REVIEW"):
                g.daily_watch(CAL,history,CAL[I],at(I-1),at(I,8),comparable_basis_declared=False)
            m.return_value={**z,"trend":"MIXED_OR_WEAK"}
            self.assertIsNone(g.daily_watch(CAL,history,CAL[I],at(I-1),at(I,8),comparable_basis_declared=True))

    def test_score_catalog_uses_only_identity_and_score(self):
        report={"status":"V111H_DYNAMIC_HOLDING_RESEARCH_COMPLETE","baseline_sha256":g.BASE_SHA,
            "research_rows":1005064,"signals":96,"model_release":"BLOCKED","trade_authorized":False,
            "model_selected":False,"historical_availability_verified":False,"actual_predictions_issued":0,
            "approved_training_rows":0,"records":[{"date":"2025-01-02","stock_id":str(1000+j),
                "market":"twse","score":.01*j,"policies":{"future_outcome":"ignored"}} for j in range(96)]}
        scores=g.extract_scores(report)
        self.assertEqual(len(scores),96)
        self.assertEqual(scores["twse","1005",date(2025,1,2)],.05)
        report["records"][-1]["stock_id"]="1000"
        with self.assertRaisesRegex(ValueError,"DUPLICATE_SCORE"):g.extract_scores(report)
        report["trade_authorized"]=True
        with self.assertRaisesRegex(ValueError,"RESEARCH_REPORT_SCOPE"):g.extract_scores(report)

    def test_recent_anomaly_and_stale_suppression(self):
        x=ready()
        for j in range(6):
            now=tick(x,j*60+1,j+1,100+j)
        now=tick(x,371,7,106)
        r=g.fusion(x,[],100000,[],LIMITS,now)
        self.assertEqual(len(r["recent_observed_anomalies"]),1)
        self.assertEqual(g.fusion(x,[],100000,[],LIMITS,now+timedelta(seconds=15))["recent_observed_anomalies"],[])

if __name__=="__main__":unittest.main()
