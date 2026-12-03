import unittest
from datetime import date,timedelta
from decimal import Decimal as D
from scripts import v103_staged_position_research as v

def fixture():
    cal=[(date(2024,1,1)+timedelta(days=i)).isoformat() for i in range(30)]
    rows=[{"date":d,"open":100,"high":101,"low":99,"close":100,
           "assumed_fillable":True} for d in cal]
    return cal,rows

def signal(c,i,state="EARLY_BREAKOUT_CANDIDATE",stop=90,cap=150):
    return {"market":"twse","stock_id":"2330","as_of":c[i],"regime":state,
            "structural_stop":stop,"entry_cap":cap}

def bar(r,i,p,**kw):
    r[i].update({"open":p,"high":p+1,"low":p-1,"close":p}|kw)

def run(c,r,s,**kw):
    opts=dict(market="twse",stock_id="2330",start_date=c[19],end_date=c[-1],
              capital=100000,exposure_cap=".8",risk_budget=".1",tranches=[".4",".25",".15"],
              buy_cost=0,sell_cost=0,slippage=0,policy="fixed_stop")
    return v.simulate(c,r,s,**(opts|kw))

class StagedPosition(unittest.TestCase):
    def test_next_open_and_no_forced_exit(self):
        c,r=fixture()
        a=run(c,r,[signal(c,19)])
        self.assertEqual(a["events"][0]["date"],c[20])
        self.assertEqual(a["shares"],400)
        self.assertEqual(a["status"],"OPEN_CENSORED")
        self.assertEqual(D(a["ending_marked_nav"]),100000)
    def test_risk_budget(self):
        c,r=fixture()
        a=run(c,r,[signal(c,19)],risk_budget=".01")
        self.assertEqual(a["shares"],100)
    def test_add_only_at_profit(self):
        c,r=fixture()
        for i in range(21,30):
            bar(r,i,110)
        a=run(c,r,[signal(c,19),signal(c,21,"CONTINUATION_BREAKOUT_CANDIDATE",95)])
        self.assertEqual([x["action"] for x in a["events"]],["ENTRY","ADD"])
        self.assertEqual(a["shares"],627)
        self.assertEqual(D(a["sessions"][2]["next_stop"]),95)
    def test_no_average_down(self):
        c,r=fixture()
        bar(r,21,110)
        bar(r,22,99)
        a=run(c,r,[signal(c,19),signal(c,21,"CONTINUATION_BREAKOUT_CANDIDATE",95)])
        self.assertEqual(a["events"][-1]["action"],"ADD_REJECTED_OPEN")
        self.assertEqual(a["shares"],400)
    def test_no_add_without_floating_profit(self):
        c,r=fixture()
        a=run(c,r,[signal(c,19),signal(c,21,"CONTINUATION_BREAKOUT_CANDIDATE")])
        self.assertEqual(len(a["events"]),1)
    def test_reduce_once_and_exit(self):
        c,r=fixture()
        a=run(c,r,[signal(c,19),signal(c,21,"UPTREND_DETERIORATION_WARNING"),
                   signal(c,22,"UPTREND_DETERIORATION_WARNING"),signal(c,24,"STRUCTURAL_REVERSAL_RISK")])
        self.assertEqual([x["action"] for x in a["events"]],["ENTRY","REDUCE","EXIT"])
        self.assertEqual([x["shares"] for x in a["events"]],[400,200,200])
        self.assertEqual(a["shares"],0)
        self.assertEqual(D(a["cash"]),100000)
    def test_stop_priority_over_add(self):
        c,r=fixture()
        bar(r,21,110)
        bar(r,22,85)
        a=run(c,r,[signal(c,19),signal(c,21,"CONTINUATION_BREAKOUT_CANDIDATE",95)])
        self.assertEqual([x["action"] for x in a["events"]],["ENTRY","STOP_OPEN_GAP"])
        self.assertEqual(D(a["events"][-1]["raw_price"]),85)
    def test_no_same_bar_trail(self):
        c,r=fixture()
        bar(r,20,100,high=150,low=95,close=140)
        bar(r,21,140,high=145,low=134)
        a=run(c,r,[signal(c,19)],policy="percent10")
        self.assertEqual(a["events"][-1]["date"],c[21])
        self.assertEqual(D(a["events"][-1]["raw_price"]),135)
    def test_entry_day_stop(self):
        c,r=fixture()
        r[20]["low"]=89
        a=run(c,r,[signal(c,19)])
        self.assertEqual([x["action"] for x in a["events"]],["ENTRY","STOP_TOUCH"])
    def test_reentry_cooldown(self):
        c,r=fixture()
        a=run(c,r,[signal(c,19),signal(c,20,"STRUCTURAL_REVERSAL_RISK"),
                   signal(c,22),signal(c,24)])
        self.assertEqual([x["date"] for x in a["events"]],[c[20],c[21],c[25]])
        self.assertEqual(a["campaigns"],2)
    def test_unknown_buy_fill(self):
        c,r=fixture()
        r[20]["assumed_fillable"]=False
        a=run(c,r,[signal(c,19)])
        self.assertEqual(a["status"],"UNKNOWN_BUY_FILL")
        self.assertIsNone(a["marked_net_return"])
    def test_unknown_stop_fill(self):
        c,r=fixture()
        r[21].update(low=80,assumed_fillable=False)
        a=run(c,r,[signal(c,19)])
        self.assertEqual(a["status"],"UNKNOWN_STOP_FILL")
        self.assertIsNone(a["ending_marked_nav"])
    def test_missing_session(self):
        c,r=fixture()
        del r[22]
        self.assertEqual(run(c,r,[signal(c,19)])["unknown_date"],c[22])
    def test_cost_conservation(self):
        c,r=fixture()
        a=run(c,r,[signal(c,19),signal(c,22,"STRUCTURAL_REVERSAL_RISK")],
              buy_cost=".001",sell_cost=".004",slippage=".001")
        self.assertEqual(a["shares"],0)
        self.assertEqual(D(a["cash"])-100000,D(a["realized_net_pnl"]))
        self.assertEqual(-D(a["realized_net_pnl"]),D(a["modeled_costs"]))
    def test_final_signal_unexecuted(self):
        c,r=fixture()
        a=run(c,r,[signal(c,29)])
        self.assertTrue(a["signal_on_final_day_unexecuted"])
        self.assertEqual(a["events"],[])
    def test_invalid_config_and_identity(self):
        c,r=fixture()
        with self.assertRaisesRegex(ValueError,"CONFIG"):
            run(c,r,[],tranches=[".9"])
        with self.assertRaisesRegex(ValueError,"SIGNAL_SCOPE"):
            run(c,r,[{**signal(c,19),"stock_id":"2317"}])
        with self.assertRaisesRegex(ValueError,"SIGNAL_GEOMETRY"):
            run(c,r,[signal(c,19,stop=101)])
    def test_prefix_and_gates(self):
        c,r=fixture()
        s=[signal(c,19)]
        a=run(c,r[:23],s,end_date=c[22])
        b=run(c,r,s)
        self.assertEqual(a["sessions"],b["sessions"][:3])
        self.assertFalse(b["trade_authorized"])
        self.assertFalse(b["signal_authenticity_verified"])
        self.assertEqual(b["model_release"],"BLOCKED")

if __name__=="__main__":
    unittest.main()
