import unittest
from datetime import date,timedelta
from scripts.v51_research_settlement import settle,HORIZON,NAMES,SLIPPAGE
from scripts.v51_adaptive_ridge_research import net

def fixture():
    calendar=[]
    d=date(2026,12,1)
    while len(calendar)<21:
        if d.weekday()<5:
            calendar.append(d.isoformat())
        d+=timedelta(days=1)
    keys=[("tpex",str(6000+i)) for i in range(5)]+[("twse",str(2000+i)) for i in range(5)]
    scores={}
    for name,order in zip(NAMES,(keys,list(reversed(keys)))):
        scores[name]=[{"market":m,"stock_id":s,"rank":i+1,"research_score":10.-i,"top20pct":i<2}
                      for i,(m,s) in enumerate(order)]
    rows=[[m,s,d,10,11 if m=="tpex" else 9,100] for m,s in keys for d in calendar[1:]]
    return scores,calendar,rows

class ResearchSettlement(unittest.TestCase):
    def test_mature_cost_and_fixed_cohort_benchmark(self):
        s,c,r=fixture()
        a=settle(s,c,c[0],c[-1],r)
        self.assertEqual(a["status"],"RAW_PRICE_RESEARCH_WINDOW_COMPLETE")
        self.assertEqual(a["entry_date"],c[1])
        self.assertEqual(a["exit_date"],c[20])
        self.assertAlmostEqual(a["benchmark"]["raw_price_gross"],0.)
        for b in SLIPPAGE:
            self.assertAlmostEqual(a["models"][NAMES[0]]["net_by_slippage_bps_per_side"][str(b)],net(.1,b))
            self.assertAlmostEqual(a["models"][NAMES[1]]["net_by_slippage_bps_per_side"][str(b)],net(-.1,b))
        self.assertFalse(a["counts_as_forward_evaluation"])
        self.assertFalse(a["approved_total_return"])

    def test_immature_never_calculates_return(self):
        s,c,r=fixture()
        a=settle(s,c[:-1],c[0],c[-2],[])
        self.assertEqual(a["status"],"RESEARCH_WINDOW_NOT_MATURE")
        self.assertNotIn("models",a)
        with self.assertRaisesRegex(ValueError,"SETTLEMENT_PREMATURE_OUTCOME"):
            settle(s,c[:-1],c[0],c[-2],r)

    def test_missing_middle_session_and_action_no_replacement(self):
        s,c,r=fixture()
        r=[v for v in r if not (v[1]=="6000" and v[2]==c[10])]
        a=settle(s,c,c[0],c[-1],r,[("twse","2000")])
        self.assertEqual(a["complete_paths"],8)
        self.assertEqual(a["missing_reasons"],{"incomplete_holding_path":1,"observed_action_quarantined":1})
        self.assertEqual(a["models"][NAMES[0]]["positions"],2)
        self.assertIsNone(a["models"][NAMES[0]]["raw_price_gross"])
        self.assertIsNone(a["benchmark"]["raw_price_gross"])
        self.assertIsNone(a["models"][NAMES[1]]["net_excess_by_slippage_bps_per_side"]["10"])

    def test_duplicate_price_and_future_calendar_rejected(self):
        s,c,r=fixture()
        with self.assertRaisesRegex(ValueError,"SETTLEMENT_PRICE_KEY"):
            settle(s,c,c[0],c[-1],r+[r[0]])
        with self.assertRaisesRegex(ValueError,"SETTLEMENT_CALENDAR"):
            settle(s,c,c[0],c[-2],[])
        r[0][-1]=0
        with self.assertRaisesRegex(ValueError,"SETTLEMENT_PRICE_VALUE"):
            settle(s,c,c[0],c[-1],r)

    def test_rank_selection_and_shared_roster_guard(self):
        s,c,r=fixture()
        s[NAMES[0]][0]["top20pct"]=False
        with self.assertRaisesRegex(ValueError,"SETTLEMENT_SCORE_ORDER"):
            settle(s,c,c[0],c[-1],r)
        s,c,r=fixture()
        s[NAMES[0]][-1]["stock_id"]="2999"
        with self.assertRaisesRegex(ValueError,"SETTLEMENT_SCORE_COHORT"):
            settle(s,c,c[0],c[-1],r)
