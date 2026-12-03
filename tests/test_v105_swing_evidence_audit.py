import unittest
from copy import deepcopy
from datetime import date,timedelta
from decimal import Decimal as D
from scripts import v105_swing_evidence_audit as v

def record(base=".05",delta=".02"):
    arms={}
    for name in v.v104.ARMS:
        net=D(base)+(D(delta) if name=="atr3" else D(0))
        arms[name]={"common_end_net_wealth_return":str(net),"realized_net_return":str(net),
                    "realized":True,"open_censored":False,
                    "common_mfe_capture_ratio":str(net/D(".5")),
                    "holding_sessions":20,"single_position_close_mark_drawdown":"-.05",
                    "known_preexit_high_giveback_fraction":".1",
                    "post_exit_high_vs_exit_price":{"5":".1","20":".2"}}
    return {"status":"MATCHED_SCENARIO_COMPLETE","arms":arms}

def fixture():
    groups=[[record(delta=".02")]*3,[record(delta="-.01")]]
    windows=[]
    for i,g in enumerate(groups):
        a=date(2023,1,1)+timedelta(days=200*i)
        windows.append({"anchor":a.isoformat(),"last_search_date":(a+timedelta(days=4)).isoformat(),
            "latest_common_end":(a+timedelta(days=124)).isoformat(),"summary":v.v104.summarize(g)})
    all_rows=sum(groups,[])
    return {"status":"V104_PRICE_VOLUME_PILOT_COMPLETE","snapshot_sha256":v.pilot.SNAPSHOT_HASH,
            "observed_event_sha256":v.pilot.FINAL_HASH,"model_release":"BLOCKED","trade_authorized":False,
            "portfolio_performance":False,"no_model_or_policy_selected":True,
            "warmup_sessions":v.pilot.WARMUP,"search_sessions":v.pilot.SEARCH,
            "common_outcome_sessions":v.pilot.COMMON,"cost_scenario":dict(v.pilot.COSTS),
            "counts":{"selected_signals":4},"window_count":2,"windows":windows,
            v.GROUPS[0]:v.v104.summarize(all_rows),v.GROUPS[1]:v.v104.summarize(all_rows[:2]),
            v.GROUPS[2]:v.v104.summarize(all_rows[:1])}

class SwingEvidenceAudit(unittest.TestCase):
    def test_matched_count_and_subsets(self):
        r=v.audit(fixture())
        self.assertEqual([r["groups"][k]["matched"] for k in v.GROUPS],[4,2,1])
        self.assertEqual(r["nonempty_windows"],2)
        self.assertEqual(D(r["largest_window_share"]),D(".75"))
    def test_window_robustness(self):
        x=v.audit(fixture())["all_raw_window_robustness"]["atr3"]
        self.assertEqual((x["positive_delta_windows"],x["negative_delta_windows"]),(1,1))
        self.assertEqual(D(x["equal_window_mean_delta"]),D(".005"))
        self.assertEqual(D(x["leave_one_window_out_min_delta"]),D("-.01"))
        self.assertEqual(D(x["leave_one_window_out_max_delta"]),D(".02"))
    def test_small_sample_gate(self):
        a=v.audit(fixture())
        self.assertFalse(a["diagnostic_floor_pass"])
        self.assertEqual(len(a["diagnostic_floor_failures"]),2)
        self.assertTrue(a["no_policy_selected"])
    def test_zero_sample(self):
        r=fixture()
        for k in v.GROUPS:
            r[k]=v.v104.summarize([])
        for w in r["windows"]:
            w["summary"]=v.v104.summarize([])
        r["counts"]["selected_signals"]=0
        a=v.audit(r)
        self.assertIsNone(a["largest_window_share"])
        self.assertIsNone(a["all_raw_window_robustness"]["atr3"]["equal_window_mean_delta"])
    def test_bad_arm_count(self):
        r=fixture()
        r[v.GROUPS[0]]["arms"]["atr3"]["realized"]=3
        with self.assertRaisesRegex(ValueError,"ARM_COUNTS"):
            v.audit(r)
    def test_bad_delta(self):
        r=fixture()
        r[v.GROUPS[0]]["arms"]["atr3"]["mean_paired_delta_vs_hold20"]=".5"
        with self.assertRaisesRegex(ValueError,"PAIRED_DELTA"):
            v.audit(r)
    def test_bad_window_mean(self):
        r=fixture()
        a=r["windows"][0]["summary"]["arms"]["atr3"]
        a["mean_common_end_net_return"]=".08"
        a["mean_paired_delta_vs_hold20"]=".03"
        with self.assertRaisesRegex(ValueError,"WINDOW_MEAN"):
            v.audit(r)
    def test_window_conservation(self):
        r=fixture()
        r["windows"].pop()
        r["window_count"]=1
        with self.assertRaisesRegex(ValueError,"WINDOW_CONSERVATION"):
            v.audit(r)
    def test_overlapping_windows(self):
        r=fixture()
        r["windows"][1]["anchor"]=r["windows"][0]["latest_common_end"]
        with self.assertRaisesRegex(ValueError,"WINDOW_ORDER"):
            v.audit(r)
    def test_subset_count(self):
        r=fixture()
        r[v.GROUPS[2]]=deepcopy(r[v.GROUPS[0]])
        with self.assertRaisesRegex(ValueError,"SUBSET_COUNTS"):
            v.audit(r)
    def test_nonfinite(self):
        r=fixture()
        r[v.GROUPS[0]]["arms"]["atr3"]["mean_common_end_net_return"]="NaN"
        with self.assertRaisesRegex(ValueError,"NUMBER"):
            v.audit(r)
    def test_pins_and_release(self):
        r=fixture()
        r["snapshot_sha256"]="bad"
        with self.assertRaisesRegex(ValueError,"REPORT_PIN_FIELDS"):
            v.audit(r)
        r=fixture()
        r["trade_authorized"]=True
        with self.assertRaisesRegex(ValueError,"RESEARCH_GATES"):
            v.audit(r)
    def test_capture_reconciliation(self):
        r=fixture()
        r["windows"][0]["summary"]["arms"]["atr3"]["mean_common_mfe_capture"]=".9"
        with self.assertRaisesRegex(ValueError,"WINDOW_CAPTURE_MEAN"):
            v.audit(r)
    def test_followup_bounds(self):
        r=fixture()
        r[v.GROUPS[0]]["arms"]["atr3"]["post_exit_continuation"]["20"]["known"]=5
        with self.assertRaisesRegex(ValueError,"FOLLOWUP"):
            v.audit(r)

if __name__=="__main__":
    unittest.main()
