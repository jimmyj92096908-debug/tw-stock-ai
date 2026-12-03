import unittest
from unittest.mock import patch
from scripts import v92_overlap_priority_backfill as v

CAL=[f"2025-01-{d:02}" for d in range(1,22)]

def jobs(d):
    return {(d,m,k) for m in v.V88.MARKETS for k in v.V88.KINDS}

def targets(indices):
    return {CAL[i]:(CAL[i+1],100+i) for i in indices}

class Priority(unittest.TestCase):
    def test_contiguous_window_and_budget(self):
        t=targets(range(20))
        w=v.choose_window(CAL,t,set(),"2025")
        self.assertEqual(w["start"],CAL[10])
        self.assertEqual(w["end"],CAL[19])
        self.assertEqual(w["potential_new_overlap_signal_dates"],10)
        self.assertEqual(w["pending_requests"],40)
    def test_existing_dates_not_counted(self):
        t=targets([0,1,2])
        done=jobs(CAL[0])|jobs(CAL[1])
        w=v.choose_window(CAL,t,done,"2025")
        self.assertEqual(w["potential_new_overlap_signal_dates"],1)
        self.assertEqual(w["potential_baseline_rows"],102)
        self.assertLessEqual(w["pending_requests"],40)
    def test_no_remaining_target(self):
        self.assertIsNone(v.choose_window(CAL,targets([0]),jobs(CAL[0]),"2025"))
    def test_wrong_year_not_selected(self):
        self.assertIsNone(v.choose_window(CAL,targets([0,1]),set(),"2024"))
    def test_partial_day_not_complete(self):
        done=jobs(CAL[0])
        done.pop()
        self.assertFalse(v.complete(CAL[0],done))
        self.assertEqual(v.coverage(CAL,targets([0]),done)["overlap_source_dates"],0)
    def test_coverage_counts_exact(self):
        done=jobs(CAL[0])|jobs(CAL[3])
        a=v.coverage(CAL,targets([0,1]),done)
        self.assertEqual(a["complete_source_days"],2)
        self.assertEqual(a["authenticated_sources"],8)
        self.assertEqual(a["overlap_source_dates"],1)
        self.assertEqual(a["potential_baseline_rows"],100)
    def test_target_report_rejects_wrong_scope(self):
        with self.assertRaisesRegex(ValueError,"V91_SCOPE"):
            v.target_days({"status":"WRONG"},CAL)
    def test_target_dates_use_previous_session(self):
        cal=[f"2025-01-{d:02}" for d in range(1,22)]
        report={"status":"V91_EXACT_24_FACTOR_OVERLAP_COMPLETE",
                "keyed_feature_sha256":v.overlap.FEATURE_SHA,
                "v90_report_sha256":v.PARENT_V90,"research_rows":v.overlap.TOTAL,
                "research_dates":810,"complete24_signal_dates":4,"totals":{"complete24":3570},
                "approved_training_rows":0,"model_release":"BLOCKED","trade_authorized":False,
                "daily":[{"date":cal[1],"market":"twse","base15":100}]}
        with self.assertRaisesRegex(ValueError,"V91_BASE_CONSERVATION"):
            v.target_days(report,cal)
        report["daily"].append(dict(report["daily"][0]))
        with self.assertRaisesRegex(ValueError,"V91_DAILY_SCOPE"):
            v.target_days(report,cal)

if __name__=="__main__":
    unittest.main()
