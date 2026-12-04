from copy import deepcopy
import unittest
from scripts import v111_model_reliability_audit as e
from tests.test_v111_regime_interaction_research import block,CAL

def reports():
    days={(i,m):block(i,j) for i in range(1,len(CAL)) for j,m in enumerate(e.c.MARKETS)}
    base={"year":"fixture","horizon":20,**e.c.compare(days,CAL,140,270,20)}
    regime=e.d.compare(days,CAL,140,270,20,base)
    return base,regime

class Reliability(unittest.TestCase):
    def test_date_weight_and_leave_one_out(self):
        z=e.daily_summary([1.,-2.,3.])
        self.assertAlmostEqual(z["mean"],2/3)
        self.assertEqual(z["positive"],2)
        self.assertEqual(z["negative"],1)
        self.assertAlmostEqual(z["leave_one_date_out_min"],-.5)
        self.assertAlmostEqual(z["leave_one_date_out_max"],2.)
        self.assertIsNone(e.daily_summary([1.])["leave_one_date_out_min"])
        self.assertIsNone(e.daily_summary([])["mean"])

    def test_common_dates_and_missing_not_zero(self):
        rows=[{"date":"a","base15":1.,"market21":3.,"regime36":2.},
            {"date":"a","base15":2.,"market21":None,"regime36":5.},
            {"date":"b","base15":4.,"market21":5.,"regime36":2.},
            {"date":"c","base15":None,"market21":6.,"regime36":7.}]
        pair=e.compare_metric(rows,lambda v:v,("base15","regime36"))
        all3=e.compare_metric(rows,lambda v:v,e.MODELS)
        self.assertEqual(pair["eligible_market_windows"],3)
        self.assertEqual(pair["eligible_dates"],2)
        self.assertEqual(pair["delta_vs_base15"]["regime36"]["mean"],0.)
        self.assertEqual(all3["eligible_market_windows"],2)
        self.assertEqual(all3["excluded_market_windows"],2)
        self.assertEqual(all3["delta_vs_base15"]["regime36"]["mean"],-.5)
        self.assertEqual(all3["model_absolute"]["base15"]["mean"],2.5)

    def test_real_fold_replay_fixture(self):
        a,b=reports();r=e.audit_fold(a,b)
        self.assertEqual(r["market_windows"],12)
        self.assertEqual(r["evaluation_dates"],6)
        self.assertEqual(r["pair_ic"]["eligible_dates"],6)
        self.assertEqual(r["missing_outcomes"]["base15"]["selected_missing"],0)
        self.assertAlmostEqual(r["pair_ic"]["delta_vs_base15"]["regime36"]["mean"],
            b["paired_rank_ic_delta"]["equal_date_weight"]["mean"])

    def test_tamper_rejected(self):
        a,b=reports()
        bad=deepcopy(b);bad["windows"][0]["base15"]["rows"]+=1
        with self.assertRaisesRegex(ValueError,"BASE_WINDOW_PARITY"):e.audit_fold(a,bad)
        bad=deepcopy(b);bad["paired_rank_ic_delta"]["equal_date_weight"]["mean"]+=1
        with self.assertRaisesRegex(ValueError,"IC_REPLAY"):e.audit_fold(a,bad)
        bad=deepcopy(a);bad["models"]["market21"]["windows"][0]["market"]="wrong"
        with self.assertRaisesRegex(ValueError,"WINDOW_KEY"):e.audit_fold(bad,b)

    def test_missing_outcome_gate(self):
        a,b=reports()
        r=deepcopy(a["models"]["base15"]["windows"][0])
        r["missing_labels"]=1;r["selected_known"]-=1
        with self.assertRaisesRegex(ValueError,"OUTCOME_SCOPE"):e.validate_window(r)
        r["complete_selected_mean_net"]={str(k):None for k in e.c.COSTS}
        e.validate_window(r)
        r["missing_labels"]=0
        with self.assertRaisesRegex(ValueError,"WINDOW_COUNTS"):e.validate_window(r)

if __name__=="__main__":unittest.main()
