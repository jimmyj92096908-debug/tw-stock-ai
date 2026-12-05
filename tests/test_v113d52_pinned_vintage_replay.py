from copy import deepcopy
import unittest
from unittest.mock import patch
from scripts import v113d52_pinned_vintage_replay as d

def diagnostic():
    return {"status":"V113D51_SEED_QUOTE_DIAGNOSTICS_COMPLETE","date":d.DAY,
        "week_source_sha256":d.a.WEEK_SHA,"seed_records_sha256":d.daily.SEED_PIN,
        "seed_authenticated":True,"original_source_pins_verified":True,
        "seed_rows":1486,"original_mismatch_rows":0,"recovered_mismatch_rows":74,
        "observed_action_seed_rows":0,"original_all_exact":True,"recovered_all_exact":False,
        "counts_by_market":deepcopy(d.EXPECTED),"source_vintage_selected":False,
        "exact_comparison_preserved":True,"feature_recomputation_executed":False,
        "full_snapshot_reopened":False,"real_vaults_opened":1,"trade_authorized":False,
        "model_release":"BLOCKED",
        **{k:0 for k in ("http_requests","model_fit_runs","actual_predictions_issued",
            "approved_training_rows","approved_total_return_rows","production_neon_writes",
            "line_messages_sent","orders_submitted")},
        "differences":[{"market":"twse","stock_id":str(2000+i),"original_differences":[],
            "recovered_differences":["volume","raw_volume"],"observed_action":False}
            for i in range(74)]}

class PinnedVintage(unittest.TestCase):
    def test_valid_full_report(self):
        r=diagnostic()
        self.assertEqual(d.validate_diagnostic(r),r["differences"])
    def test_price_or_action_change_blocks(self):
        for field,value in (("recovered_differences",["close","raw_close"]),
                            ("original_differences",["volume"]),
                            ("observed_action",True)):
            r=diagnostic();r["differences"][0][field]=value
            with self.assertRaisesRegex(ValueError,"NOT_VOLUME_ONLY_REVIEW"):
                d.validate_diagnostic(r)
    def test_missing_duplicate_or_unsorted_detail_blocks(self):
        r=diagnostic();r["differences"].pop()
        with self.assertRaisesRegex(ValueError,"DIAGNOSTIC_DETAIL_COUNT"):
            d.validate_diagnostic(r)
        for duplicate in (True,False):
            r=diagnostic()
            if duplicate:r["differences"][0]=deepcopy(r["differences"][1])
            else:r["differences"].reverse()
            with self.assertRaisesRegex(ValueError,"DIAGNOSTIC_ORDER"):
                d.validate_diagnostic(r)
    def test_original_cohort_selected_without_mutation(self):
        r=diagnostic();old={("twse","quote"):{"original":100}}
        new={"prices":{("twse","quote"):{"recovered":101}},"affected":set(),"bodies":{}}
        before=deepcopy(new);old_before=deepcopy(old)
        with patch.object(d.d,"diagnose",return_value=(d.EXPECTED,r["differences"])):
            result=d.select_initial([],old,new,r)
        self.assertEqual(result["prices"],old_before)
        self.assertEqual(new,before)
        self.assertEqual(old,old_before)
        self.assertEqual(result["bodies"],new["bodies"])
    def test_actual_replay_must_match_entire_diagnostic(self):
        r=diagnostic();rows=deepcopy(r["differences"]);rows[-1]["stock_id"]="2999"
        with patch.object(d.d,"diagnose",return_value=(d.EXPECTED,rows)):
            with self.assertRaisesRegex(ValueError,"DIAGNOSTIC_REPLAY_DRIFT"):
                d.select_initial([],{}, {},r)
    def test_scope_and_side_effects_block(self):
        for key,value in (("original_all_exact",False),("model_fit_runs",1),
                          ("orders_submitted",1),("source_vintage_selected",True)):
            r=diagnostic();r[key]=value
            with self.assertRaisesRegex(ValueError,"DIAGNOSTIC_SCOPE"):
                d.validate_diagnostic(r)

if __name__=="__main__":unittest.main()
