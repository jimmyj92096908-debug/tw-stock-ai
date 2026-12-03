import unittest
from datetime import date,timedelta
from scripts import v106_execution_evidence_research as v

C=[(date(2024,1,1)+timedelta(days=i)).isoformat() for i in range(30)]
M="twse"; S="2330"

def row(i,**kw):
    return dict(date=C[i],open=100,high=101,low=99,close=100,assumed_fillable=True)|kw

def ex(i,**kw):
    return dict(market=M,stock_id=S,session=C[i],available_at=C[i]+"T08:00:00+08:00",
                source="synthetic",trading_state="NORMAL",limit_mode="BOUNDED",
                lower=90,upper=110,price_basis_status="COMPARABLE")|kw

def ds(i,close=False,**kw):
    return dict(market=M,stock_id=S,session=C[i],cutoff=C[i]+("T13:30:00+08:00" if close else "T08:00:00+08:00"),
                state="NORMAL_DISPOSITION_STATUS")|kw

def signal(i,regime="EARLY_BREAKOUT_CANDIDATE"):
    return dict(market=M,stock_id=S,as_of=C[i],regime=regime,structural_stop=90,entry_cap=120)

def adapt(r,e=None,d=None):
    return v.adapt(r,market=M,stock_id=S,evidence=e,disposition=d)

def fixture():
    return [row(i) for i in range(30)],[ex(i) for i in range(30)],[ds(i) for i in range(30)],[ds(i,True) for i in range(30)]

def run(r,e,d,cl,signals=None):
    return v.replay(C,r,[signal(20)] if signals is None else signals,
        market=M,stock_id=S,execution_evidence=e,disposition_evidence=d,
        close_disposition_evidence=cl,start_date=C[20],end_date=C[-1],
        capital=100000,exposure_cap=".8",risk_budget=".1",
        tranches=[".4",".25",".15"],buy_cost=0,sell_cost=0,slippage=0,policy="fixed_stop")

class ExecutionEvidence(unittest.TestCase):
    def test_normal_keeps_assumptions(self):
        a,d=adapt(row(20),ex(20),ds(20))
        self.assertTrue(a["assumed_buy_fillable"])
        self.assertTrue(a["assumed_sell_fillable"])
        self.assertTrue(a["new_risk_permitted"])
        self.assertTrue(d["daily_bounds_are_not_queue_or_fill_proof"])
    def test_missing_evidence(self):
        a,d=adapt(row(20))
        self.assertFalse(a["new_risk_permitted"])
        self.assertFalse(a["assumed_buy_fillable"])
        self.assertFalse(a["assumed_sell_fillable"])
    def test_no_upgrade_existing_false(self):
        a,_=adapt(row(20,assumed_fillable=False,assumed_buy_fillable=True),ex(20),ds(20))
        self.assertFalse(a["assumed_buy_fillable"])
    def test_upper_bound_separate_sides(self):
        a,d=adapt(row(20,open=110,high=110,low=110,close=110),ex(20),ds(20))
        self.assertFalse(a["assumed_buy_fillable"])
        self.assertTrue(a["assumed_sell_fillable"])
        self.assertTrue(a["new_risk_permitted"])
        self.assertTrue(d["upper_bound_all_day_candidate"])
    def test_lower_bound_touch_not_full_day(self):
        a,d=adapt(row(20,low=90),ex(20),ds(20))
        self.assertTrue(a["assumed_buy_fillable"])
        self.assertFalse(a["assumed_sell_fillable"])
        self.assertFalse(d["lower_bound_all_day_candidate"])
    def test_bounds_and_no_limit(self):
        with self.assertRaisesRegex(ValueError,"BAR_OUTSIDE_SUPPLIED_LIMITS"):
            adapt(row(20,high=111),ex(20),ds(20))
        a,_=adapt(row(20,high=111),ex(20,limit_mode="NO_LIMIT",lower=None,upper=None),ds(20))
        self.assertTrue(a["assumed_buy_fillable"])
    def test_late_evidence(self):
        with self.assertRaisesRegex(ValueError,"EXECUTION_EVIDENCE_AFTER_OPEN"):
            adapt(row(20),ex(20,available_at=C[20]+"T09:01:00+08:00"),ds(20))
        with self.assertRaisesRegex(ValueError,"DISPOSITION_AFTER_OPEN"):
            adapt(row(20),ex(20),ds(20,True))
    def test_halt_with_bar_conflict(self):
        with self.assertRaisesRegex(ValueError,"FULL_HALT_WITH_PRESENT_BAR"):
            adapt(row(20),ex(20,trading_state="HALTED"),ds(20))
    def test_replay_normal(self):
        r,e,d,cl=fixture()
        a=run(r,e,d,cl)
        self.assertEqual(a["position_scenario"]["events"][0]["action"],"ENTRY")
        self.assertEqual(a["position_scenario"]["shares"],400)
    def test_replay_open_buy_unknown(self):
        r,e,d,cl=fixture()
        r[21]=row(21,open=110,high=110,low=110,close=110)
        a=run(r,e,d,cl)["position_scenario"]
        self.assertEqual(a["status"],"UNKNOWN_BUY_FILL")
        self.assertEqual(a["shares"],0)
        self.assertIsNone(a["ending_marked_nav"])
    def test_replay_lower_limit_stop_unknown(self):
        r,e,d,cl=fixture()
        r[22]=row(22,open=90,high=90,low=90,close=90)
        a=run(r,e,d,cl)["position_scenario"]
        self.assertEqual(a["status"],"UNKNOWN_STOP_FILL")
        self.assertEqual(a["shares"],400)
        self.assertIsNone(a["ending_marked_nav"])
        self.assertEqual(len(a["events"]),1)
    def test_preopen_disposition_veto(self):
        r,e,d,cl=fixture()
        d[21]=ds(21,state="DISPOSITION")
        a=run(r,e,d,cl)["position_scenario"]
        self.assertEqual(a["events"][0]["action"],"ENTRY_BLOCKED_PREOPEN_RISK")
        self.assertEqual(a["shares"],0)
    def test_close_signal_guard(self):
        r,e,d,cl=fixture()
        cl[5]=ds(5,True,state="DISPOSITION")
        a=run(r,e,d,cl)
        self.assertTrue(a["guarded_signals"][0]["new_risk_blocked"])
        self.assertEqual(a["position_scenario"]["events"],[])
    def test_missing_halt_not_fabricated(self):
        r,e,d,cl=fixture()
        del r[22]
        e[22]=ex(22,trading_state="HALTED")
        a=run(r,e,d,cl)["position_scenario"]
        self.assertEqual(a["status"],"UNKNOWN_MISSING_SESSION")
        self.assertEqual(a["unknown_date"],C[22])
        self.assertEqual(a["shares"],400)
    def test_basis_quarantine(self):
        r,e,d,cl=fixture()
        e[25]=ex(25,price_basis_status="CHANGED")
        a=run(r,e,d,cl)
        self.assertEqual(a["status"],"PRICE_BASIS_QUARANTINED")
        self.assertEqual(a["basis_unknown_or_changed_dates"],[C[25]])
        self.assertIsNone(a["position_scenario"])
    def test_restricted_exit_not_fabricated(self):
        r,e,d,cl=fixture()
        d[23]=ds(23,state="DISPOSITION")
        a=run(r,e,d,cl,[signal(20),signal(22,"STRUCTURAL_REVERSAL_RISK")])
        self.assertEqual(a["guarded_signals"][-1]["regime"],"STRUCTURAL_REVERSAL_RISK")
        self.assertEqual(a["position_scenario"]["status"],"UNKNOWN_SCHEDULED_SELL_FILL")
        self.assertEqual(a["position_scenario"]["shares"],400)
    def test_no_release(self):
        a=run(*fixture())
        self.assertFalse(a["trade_authorized"])
        self.assertFalse(a["fillability_verified"])
        self.assertTrue(a["pending_execution_not_modeled"])
        self.assertEqual(a["model_release"],"BLOCKED")

if __name__=="__main__":
    unittest.main()
