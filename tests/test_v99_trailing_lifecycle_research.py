import unittest
from datetime import date,timedelta
from decimal import Decimal as D
from scripts import v99_trailing_lifecycle_research as v

def fixture():
    cal=[(date(2024,1,1)+timedelta(days=i)).isoformat() for i in range(25)]
    rows=[{"date":d,"open":100,"high":101,"low":99,"close":100,
           "assumed_fillable":True} for d in cal]
    return cal,rows

def run(cal,rows,policy="percent10",**kw):
    opts={"signal_date":cal[19],"end_date":cal[-1],"initial_stop":90,"entry_cap":105,"policy":policy}
    return v.simulate(cal,rows,**(opts|kw))

class TrailingLifecycle(unittest.TestCase):
    def test_entry_next_session_and_peak_not_presignal(self):
        cal,rows=fixture()
        rows[18]["high"]=200
        r=run(cal,rows)
        self.assertEqual(r["entry_date"],cal[20])
        self.assertEqual(D(r["sessions"][0]["peak_before_bar"]),100)
        self.assertEqual(D(r["sessions"][0]["next_stop"]),D("90.9"))
    def test_no_same_bar_ratchet(self):
        cal,rows=fixture()
        rows[20].update(high=150,low=95,close=140)
        rows[21].update(open=140,high=145,low=134,close=140)
        r=run(cal,rows)
        self.assertEqual(D(r["sessions"][0]["active_stop"]),90)
        self.assertEqual(D(r["sessions"][0]["next_stop"]),135)
        self.assertEqual(r["sessions"][0]["next_stop_effective_date"],cal[21])
        self.assertEqual(r["exit_date"],cal[21])
        self.assertEqual(D(r["exit_price"]),135)
    def test_gap_exit_uses_open(self):
        cal,rows=fixture()
        rows[20].update(high=120,close=115)
        rows[21].update(open=102,high=105,low=100,close=103)
        r=run(cal,rows)
        self.assertEqual(r["exit_reason"],"STOP_OPEN_GAP")
        self.assertEqual(D(r["exit_price"]),102)
    def test_entry_cap_and_stop(self):
        cal,rows=fixture()
        for price in (106,90):
            rows[20].update(open=price,high=price+1,low=price-1,close=price)
            self.assertEqual(run(cal,rows)["status"],"ENTRY_REJECTED_OPEN")
    def test_unknown_entry_fill(self):
        cal,rows=fixture()
        del rows[20]["assumed_fillable"]
        r=run(cal,rows)
        self.assertEqual(r["status"],"UNKNOWN_ENTRY_FILL")
        self.assertIsNone(r["entry_price"])
    def test_unknown_exit_fill(self):
        cal,rows=fixture()
        rows[21].update(low=80,assumed_fillable=False)
        r=run(cal,rows)
        self.assertEqual(r["status"],"UNKNOWN_EXIT_FILL")
        self.assertIsNone(r["gross_price_return"])
    def test_missing_session(self):
        cal,rows=fixture()
        del rows[22]
        r=run(cal,rows)
        self.assertEqual(r["status"],"UNKNOWN_MISSING_SESSION")
        self.assertEqual(r["unknown_date"],cal[22])
    def test_stop_and_target_ambiguity(self):
        cal,rows=fixture()
        rows[20].update(high=130,low=85)
        r=run(cal,rows,"fixed_target",target=120)
        self.assertTrue(r["sessions"][0]["intrabar_ambiguous"])
        self.assertEqual(D(r["exit_price"]),90)
    def test_fixed_target_vs_runner(self):
        cal,rows=fixture()
        for i,p in enumerate((120,125,130,135,140),20):
            rows[i].update(open=p-1 if i>20 else 100,high=p+1,low=p-2 if i>20 else 99,close=p)
        a=run(cal,rows,"fixed_target",target=110)
        b=run(cal,rows,"percent10")
        self.assertEqual(a["exit_reason"],"TARGET_TOUCH")
        self.assertEqual(b["status"],"OPEN_CENSORED")
        self.assertIsNone(b["gross_price_return"])
        self.assertEqual(D(b["last_observed_close"]),140)
    def test_monotone_atr_stop(self):
        cal,rows=fixture()
        rows[20].update(high=110,close=109)
        rows[21].update(open=110,high=120,low=108,close=118)
        rows[22].update(open=118,high=125,low=115,close=123)
        rows[23].update(open=123,high=130,low=120,close=127)
        rows[24].update(open=128,high=140,low=125,close=139)
        for policy in ("atr2","atr3","atr4","ma20"):
            r=run(cal,rows,policy)
            stops=[D(x["active_stop"]) for x in r["sessions"]]
            self.assertEqual(stops,sorted(stops))
            self.assertFalse(r["trade_authorized"])
    def test_swing_confirmation(self):
        cal,rows=fixture()
        prices=[100,102,104,106,100,103,105,107]
        b=v.wave.validate([{"date":cal[i],"open":p,"close":p,"high":p+1,"low":p-1}
                           for i,p in enumerate(prices)])
        self.assertIsNone(v.candidate("swing_low",b[:-1],D(108),0))
        self.assertEqual(v.candidate("swing_low",b,D(108),0),D(99))
        self.assertIsNone(v.candidate("swing_low",b,D(108),5))
    def test_bad_scope(self):
        cal,rows=fixture()
        with self.assertRaisesRegex(ValueError,"POLICY_TARGET"):
            run(cal,rows,"atr3",target=120)
        with self.assertRaisesRegex(ValueError,"MISSING_SIGNAL_HISTORY"):
            run(cal,rows[:10]+rows[11:])
        with self.assertRaisesRegex(ValueError,"CALENDAR"):
            run(cal[::-1],rows)
    def test_prefix_invariance(self):
        cal,rows=fixture()
        a=run(cal,rows[:22],end_date=cal[21])
        rows[-1].update(high=500,close=490)
        b=run(cal,rows)
        self.assertEqual(a["sessions"],b["sessions"][:2])
    def test_no_forced_expiry_and_flags(self):
        cal,rows=fixture()
        r=run(cal,rows,"fixed_stop")
        self.assertEqual(r["status"],"OPEN_CENSORED")
        self.assertEqual(len(r["sessions"]),5)
        self.assertIsNone(r["exit_date"])
        self.assertFalse(r["costs_included"])
        self.assertFalse(r["corporate_actions_verified"])
        self.assertEqual(r["model_release"],"BLOCKED")

if __name__=="__main__":
    unittest.main()
