import json
import unittest
from scripts import v112m_multi_monitor_console as m

def replay():
    d=m.Demo();views=[]
    while not d.done:views.append(d.step())
    return d,views

class MultiConsole(unittest.TestCase):
    def test_initial_and_deterministic_replay(self):
        d=m.Demo();q=d.view()
        self.assertEqual(q["mode"],"SYNTHETIC_MULTI_REPLAY_ONLY")
        self.assertEqual(q["recovery"]["state"],"READY")
        self.assertEqual(q["segments"],{})
        self.assertTrue(all(r["current"] is None for r in m.display_rows(q)))
        a,one=replay();_,two=replay()
        self.assertEqual(one,two)
        self.assertEqual(a.step(),one[-1])
        self.assertEqual(len(one),24)
        self.assertEqual(one[-1]["recovery"]["state"],"TERMINAL")
        self.assertEqual(one[-1]["recovery"]["reason"],"USER_STOP")

    def test_disconnect_and_new_generation_prices(self):
        _,views=replay()
        backoff=next(v for v in views if v["recovery"]["state"]=="BACKOFF")
        rows=m.display_rows(backoff)
        self.assertTrue(all(r["current"] is None for r in rows))
        self.assertEqual([r["historical"] for r in rows],["106","504"])
        self.assertEqual([r["historical_generation"] for r in rows],[1,1])
        new=views[15]
        self.assertEqual(new["recovery"]["generation"],2)
        self.assertTrue(all(r["current"] is None for r in m.display_rows(new)))
        first=m.display_rows(views[16])
        self.assertEqual(first[0]["current"],"108")
        self.assertIsNone(first[1]["current"])
        self.assertEqual(first[1]["historical_generation"],1)
        self.assertEqual([r["historical"] for r in m.display_rows(views[-1])],["109","496"])
        self.assertTrue(all(r["current"] is None for r in m.display_rows(views[-1])))

    def test_chart_generation_and_symbol_isolation(self):
        _,views=replay();v=views[-1]
        one=m.chart_data(v,"2330",1,1)
        two=m.chart_data(v,"2330",1,2)
        other=m.chart_data(v,"6488",1,2)
        self.assertEqual([r["close"] for r in one["rows"]],["100","102","101","104","103"])
        self.assertEqual([r["close"] for r in two["rows"]],["108","107"])
        self.assertEqual([r["close"] for r in other["rows"]],["495","497"])
        self.assertTrue(two["rows"][0]["partial_start"])
        self.assertTrue(all(r["volume"]==10 for r in two["rows"]))
        self.assertFalse(two["segments_merged"])
        self.assertFalse(two["active"])
        self.assertFalse(two["completeness_verified"])
        self.assertTrue(all(not r["completeness_verified"] for r in two["rows"]))

    def test_unfinished_minute_never_finalized_on_disconnect(self):
        d=m.Demo()
        while d.index<len(m.TIMELINE)-1:d.step()
        before=d.view()
        self.assertEqual(before["simulated_at"],"2026-12-07T09:07:20+08:00")
        for sid,expected,last in (("2330",["108","107"],"109"),("6488",["495","497"],"496")):
            bars=d.recovery.router.children[sid].bars.snapshot()
            forming=[r for r in bars["forming"] if r["period_minutes"]==1]
            self.assertEqual(len(forming),1)
            self.assertEqual(forming[0]["end"].isoformat(),"2026-12-07T09:08:00+08:00")
            self.assertEqual(str(forming[0]["close"]),last)
            self.assertEqual([r["close"] for r in m.chart_data(before,sid,1,2)["rows"]],expected)
        after=d.step()
        self.assertEqual(after["simulated_at"],"2026-12-07T09:07:30+08:00")
        self.assertIsNone(after["recovery"]["active_segment"])
        self.assertEqual(after["segments"][2],before["segments"][2])
        for row in m.display_rows(after):
            self.assertIsNone(row["current"])
            self.assertEqual(row["historical_generation"],2)
            self.assertEqual(row["historical"],{"2330":"109","6488":"496"}[row["symbol"]])
        self.assertEqual([r["close"] for r in m.chart_data(after,"2330",1,2)["rows"]],["108","107"])
        self.assertEqual([r["close"] for r in m.chart_data(after,"6488",1,2)["rows"]],["495","497"])

    def test_periods_no_fabricated_longer_bars(self):
        _,views=replay();v=views[-1]
        rows=m.chart_data(v,"2330",5,1)["rows"]
        self.assertEqual(len(rows),1)
        r=rows[0]
        self.assertEqual((r["open"],r["high"],r["low"],r["close"],r["volume"]),
            ("100","104","100","103",50))
        self.assertEqual(m.chart_data(v,"2330",5,2)["rows"],[])
        for period in (15,60):
            for generation in (1,2):
                self.assertEqual(m.chart_data(v,"2330",period,generation)["rows"],[])

    def test_chart_copy_and_active_scope(self):
        d=m.Demo()
        while d.index<14:d.step()
        v=d.view()
        z=m.chart_data(v,"2330",1,1)
        self.assertTrue(z["active"])
        z["rows"][0]["close"]="999"
        self.assertEqual(m.chart_data(v,"2330",1,1)["rows"][0]["close"],"100")
        v["segments"][1]["2330"].clear()
        self.assertEqual(len(m.chart_data(d.view(),"2330",1,1)["rows"]),5)

    def test_invalid_chart_scope(self):
        _,views=replay();v=views[-1]
        for args in (("1589",1,1),("2330",2,1),("2330",1,3),("2330",True,1)):
            with self.assertRaises(ValueError):m.chart_data(v,*args)
        with self.assertRaisesRegex(ValueError,"DISPLAY_SCOPE"):
            m.chart_data({"mode":"LIVE"},"2330",1,1)

    def test_headless_safety_and_json(self):
        _,views=replay()
        for v in views:
            json.dumps(v,allow_nan=False)
            self.assertEqual(v["model_release"],"BLOCKED")
            self.assertFalse(v["recovery"]["trade_authorized"])
            for key in ("live_connections","actual_predictions_issued","orders_submitted",
                "production_neon_writes","line_messages_sent"):self.assertEqual(v[key],0)
        r=m.selfcheck()
        self.assertEqual(r["status"],"V112M_OFFLINE_MULTI_CONSOLE_READY")
        self.assertEqual(r["segments"],2)
        self.assertEqual(r["logical_reconnects"],1)
        self.assertFalse(r["gui_opened"])
        self.assertTrue(r["synthetic_replay_only"])
        self.assertFalse(r["segments_merged"])

if __name__=="__main__":unittest.main()
