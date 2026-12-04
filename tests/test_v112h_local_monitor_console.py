import json
import unittest
from scripts import v112h_local_monitor_console as h

def replay(name):
    demo=h.Demo(name);views=[]
    while not demo.done:views.append(demo.step())
    return demo,views

class LocalConsole(unittest.TestCase):
    def test_breakout_cap_retest_failure_and_stale(self):
        demo,views=replay("breakout")
        self.assertEqual([v["fusion"]["status"] for v in views],[
            "WATCH_OBSERVATION","WATCH_OBSERVATION","WATCH_OBSERVATION",
            "BREAKOUT_OBSERVATION_UNVERIFIED","ABOVE_ENTRY_CAP",
            "BREAKOUT_RETEST_OBSERVATION","WATCH_OBSERVATION","MARKET_OBSERVATION_UNAVAILABLE"])
        q=h.display(views[-1])
        self.assertEqual(q["price"],"不可用（非即時）")
        self.assertEqual(q["historical_price"],"98.00")
        self.assertIn("假突破警示",[x[1] for x in q["events"]])
        self.assertEqual(q["score"],"無即時 AI 預測")
        self.assertEqual(demo.step(),views[-1])

    def test_holding_stop_latch_survives_recovery_and_stale(self):
        _,views=replay("holding")
        self.assertEqual([v["fusion"]["status"] for v in views],[
            "HOLDING_OBSERVATION","STOP_REVIEW_REQUIRED","STOP_REVIEW_REQUIRED","STOP_REVIEW_REQUIRED"])
        self.assertEqual(h.display(views[0])["pnl"],"1,000.00")
        self.assertEqual(h.display(views[2])["pnl"],"1,500.00")
        q=h.display(views[-1])
        self.assertEqual(q["equity"],"未知")
        self.assertEqual(q["pnl"],"未知")
        self.assertEqual(q["stop_latched"],"是（待覆核）")

    def test_other_position_missing_mark_blocks_breakout(self):
        _,views=replay("missing_mark")
        self.assertTrue(all(v["fusion"]["status"]=="PORTFOLIO_REVIEW_REQUIRED" for v in views[:-1]))
        self.assertEqual(views[-1]["fusion"]["status"],"MARKET_OBSERVATION_UNAVAILABLE")
        self.assertTrue(all(h.display(v)["equity"]=="未知" for v in views))
        self.assertTrue(all(h.display(v)["unknown"]=="2317" for v in views))

    def test_restart_has_no_old_event_or_price(self):
        demo,_=replay("holding")
        self.assertTrue(demo.monitor.stop_event)
        fresh=h.Demo("holding")
        q=h.display(fresh.view())
        self.assertEqual(q["stop_latched"],"否")
        self.assertEqual(q["price"],"不可用（非即時）")
        self.assertEqual(q["events"],[])
        self.assertEqual(q["progress"],"0/4")
        # A reset is only a synthetic replay reset; never a real position reset.
        self.assertEqual(fresh.view()["mode"],"SYNTHETIC_REPLAY_ONLY")

    def test_deterministic_json_and_safety(self):
        for name in h.SCENARIOS:
            _,a=replay(name);_,b=replay(name)
            self.assertEqual(a,b)
            for v in a:
                json.dumps(v,allow_nan=False)
                self.assertEqual(v["model_release"],"BLOCKED")
                self.assertFalse(v["fusion"]["trade_authorized"])
                for key in ("live_connections","actual_predictions_issued","orders_submitted",
                    "production_neon_writes","line_messages_sent"):
                    self.assertEqual(v[key],0)

    def test_scope_and_headless_selfcheck(self):
        with self.assertRaisesRegex(ValueError,"DEMO_SCOPE"):h.Demo("live")
        with self.assertRaisesRegex(ValueError,"DISPLAY_SCOPE"):h.display({"mode":"LIVE"})
        r=h.selfcheck()
        self.assertEqual(r["status"],"V112H_OFFLINE_CONSOLE_READY")
        self.assertEqual(set(r["scenarios"]),set(h.SCENARIOS))
        self.assertFalse(r["gui_opened"])
        self.assertTrue(r["synthetic_replay_only"])

if __name__=="__main__":unittest.main()
