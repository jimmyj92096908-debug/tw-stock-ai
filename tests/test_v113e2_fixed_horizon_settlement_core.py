import unittest
from datetime import date,timedelta
from decimal import Decimal
from scripts import v113e2_fixed_horizon_settlement_core as c

def fixture(h=5,extra=1):
    days=list(c.d.DATES)
    # Artificial dates for unit tests only, not a market calendar.
    day=date.fromisoformat(days[-1])
    for _ in range(extra):
        day+=timedelta(days=1)
        days.append(day.isoformat())
    ids=("2330","2454")
    selected=[{"stock_id":s,"rank":i+1,"score":1.-i*.1} for i,s in enumerate(ids)]
    w={"market":"twse","signal_date":days[0],"horizon":h,
        "entry_session_offset":1,"endpoint_session_offset":h,
        "entry_date_candidate":days[1],"endpoint_date_candidate":None,
        "settled":False,"net_return":None,"missing_outcome_policy":"WINDOW_NET_UNKNOWN_NO_IMPUTATION",
        "primary_stride_arm":True,"selected":selected,"selection_count":2,
        "selected_sha256":c.v.a.digest(selected)}
    sources={x:{"affected":set(),"prices":{("twse","quote"):{
        ("twse",s):{"market":"twse","stock_id":s,"open":100.,
        "high":115.,"low":90.,"close":110. if j==0 else 95.,"volume":10000}
        for j,s in enumerate(ids)}}} for x in days}
    return w,days,sources

class SettlementCore(unittest.TestCase):
    def test_pending_without_endpoint(self):
        w,days,s=fixture(extra=0)
        r=c.evaluate_window(w,days,s)
        self.assertEqual(r["counts"],{"PENDING_ENDPOINT":2})
        self.assertEqual(r["observed_holding_sessions"],4)
        self.assertIsNone(r["endpoint_date_candidate"])
        self.assertIsNone(r["equal_weight_quote_scenario_net_returns"])
        self.assertFalse(r["settled"])

    def test_exact_five_sessions_and_cost_scenarios(self):
        w,days,s=fixture()
        r=c.evaluate_window(w,days,s)
        self.assertEqual(r["endpoint_date_candidate"],days[5])
        self.assertEqual(r["observed_holding_sessions"],5)
        self.assertTrue(r["scenario_complete"])
        self.assertFalse(r["settled"])
        self.assertIsNone(r["net_return"])
        for b in c.p.COSTS:
            expected=(float(c.p.scenario_net(100,110,b))+float(c.p.scenario_net(100,95,b)))/2
            self.assertAlmostEqual(float(r["equal_weight_quote_scenario_net_returns"][str(b)]),expected,places=14)
        self.assertTrue(all(not row["actual_fill_verified"] for row in r["rows"]))

    def test_twenty_session_boundary(self):
        w,days,s=fixture(h=20,extra=15)
        r=c.evaluate_window(w,days,s)
        self.assertFalse(r["scenario_complete"])
        self.assertEqual(r["observed_holding_sessions"],19)
        w,days,s=fixture(h=20,extra=16)
        r=c.evaluate_window(w,days,s)
        self.assertTrue(r["scenario_complete"])
        self.assertEqual(r["endpoint_date_candidate"],days[20])

    def test_missing_path_never_dropped(self):
        w,days,s=fixture()
        del s[days[2]]["prices"]["twse","quote"]["twse","2330"]
        r=c.evaluate_window(w,days,s)
        self.assertEqual(r["counts"],{"OBSERVED_QUOTE_GAP_REVIEW":1,"QUOTE_SCENARIO_COMPLETE":1})
        self.assertEqual(r["path_count"],2)
        self.assertFalse(r["scenario_complete"])
        self.assertIsNone(r["equal_weight_quote_scenario_net_returns"])
        self.assertIsNone(r["rows"][0]["scenario_net_returns"])

    def test_action_including_entry_and_exit_blocks(self):
        for i in (1,3,5):
            w,days,s=fixture()
            s[days[i]]["affected"].add(("twse","2330"))
            r=c.evaluate_window(w,days,s)
            self.assertEqual(r["counts"]["OBSERVED_ACTION_REVIEW"],1)
            self.assertIsNone(r["equal_weight_quote_scenario_net_returns"])

    def test_no_reads_after_fixed_endpoint(self):
        w,days,s=fixture(extra=2)
        before=c.evaluate_window(w,days,s)
        s[days[6]]={"must_not_read":True}
        self.assertEqual(before,c.evaluate_window(w,days,s))

    def test_calendar_scope_and_missing_source(self):
        w,days,s=fixture()
        for altered in (days[:-1],days[::-1],days+[days[-1]]):
            with self.assertRaisesRegex(ValueError,"CANDIDATE_SESSION_SCOPE"):
                c.evaluate_window(w,altered,s)
        del s[days[3]]
        with self.assertRaisesRegex(ValueError,"CANDIDATE_SESSION_SCOPE"):
            c.evaluate_window(w,days,s)

    def test_selection_and_offset_tamper(self):
        w,days,s=fixture()
        w["selected"][0]["rank"]=2
        with self.assertRaisesRegex(ValueError,"SELECTION_PIN"):
            c.evaluate_window(w,days,s)
        w,days,s=fixture()
        w["endpoint_session_offset"]=6
        with self.assertRaisesRegex(ValueError,"WINDOW_SCOPE"):
            c.evaluate_window(w,days,s)

if __name__=="__main__":unittest.main()
