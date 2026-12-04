from datetime import date,datetime,timedelta
from copy import deepcopy
import unittest
from scripts import v113a_prospective_release_gate as a

def reports():
    common={"baseline_sha256":a.e.d.PARENT_SHA,"matched_matrix_sha256":a.e.d.MATRIX_SHA,
        "research_rows":a.c.TOTAL,"model_release":"BLOCKED","trade_authorized":False,
        "model_selected":False,"true_prospective_holdout":False,"historical_availability_verified":False,
        "historical_roster_verified":False,"survivorship_bias_present":True,"raw_price_labels_only":True}
    for k in ("approved_training_rows","approved_total_return_rows","actual_predictions_issued",
        "model_artifacts_persisted","production_neon_writes","line_messages_sent"):common[k]=0
    audit={**common,"status":"V111E_MODEL_RELIABILITY_AUDIT_COMPLETE","market_windows":188,
        "fold_date_slots":94,"retrospective_only":True,
        "candidate_policy":"KEEP_BASE15_AS_RESEARCH_REFERENCE_NO_WINNER_SELECTED",
        "prospective_protocol_draft":{"status":"NOT_ACTIVATED"}}
    holding={**common,"status":"V111H_DYNAMIC_HOLDING_RESEARCH_COMPLETE",
        "observation_cutoff":"2026-11-27","replayed_screened_rows":522085,"signals":96,
        "assumed_entries":65,"rejected_entries":31,"no_fixed_exit_deadline":True,
        "open_positions_not_realized":True,"corporate_actions_verified":False,
        "fillability_assumed_not_verified":True,"records":[
            {"date":"2025-01-02","stock_id":str(1000+j),"market":"twse","score":.01*j}
            for j in range(96)]}
    return audit,holding

def calendar():
    days=[];day=date(2026,12,7)
    while len(days)<65:
        if day.weekday()<5:days.append(day)
        day+=timedelta(days=1)
    return days

class ProspectiveGate(unittest.TestCase):
    def test_draft_deterministic_and_blocked(self):
        x,h=reports()
        r=a.build(x,h)
        self.assertEqual(r,a.build(deepcopy(x),deepcopy(h)))
        self.assertEqual(r["protocol_sha256"],a.digest(r["protocol"]))
        self.assertEqual(len(r["protocol"]["reference_features"]),15)
        self.assertEqual(r["protocol"]["reference_model"],"base15")
        self.assertFalse(r["protocol"]["model_winner_selected"])
        self.assertEqual(len(r["protocol"]["activation_blockers"]),9)
        self.assertFalse(r["prospective_protocol_activated"])
        self.assertFalse(r["trade_authorized"])
        self.assertEqual(r["model_release"],"BLOCKED")
        for k in ("frozen_fitted_artifacts","prospective_predictions","prospective_settlements",
            "approved_training_rows","approved_total_return_rows","model_fit_runs","http_requests",
            "production_neon_writes","line_messages_sent","orders_submitted"):
            self.assertEqual(r[k],0)

    def test_report_rejects_changed_safety_claims(self):
        for k,value in (("model_release","PASS"),("approved_training_rows",1),
            ("actual_predictions_issued",1),("true_prospective_holdout",True),
            ("historical_availability_verified",True),("trade_authorized",True),
            ("model_selected",True),("approved_total_return_rows",False)):
            x,h=reports()
            for target in (x,h):
                old=target[k];target[k]=value
                with self.assertRaises(ValueError):a.build(x,h)
                target[k]=old

    def test_report_counts_and_dynamic_policy(self):
        for k,value in (("signals",95),("assumed_entries",64),("no_fixed_exit_deadline",False),
            ("open_positions_not_realized",False),("corporate_actions_verified",True)):
            x,h=reports();h[k]=value
            with self.assertRaises(ValueError):a.build(x,h)
        x,h=reports();x["prospective_protocol_draft"]["status"]="ACTIVE"
        with self.assertRaises(ValueError):a.build(x,h)

    def test_causal_schedule_nonoverlapping(self):
        days=calendar();registered=datetime(2026,12,5,12,tzinfo=a.TZ)
        for horizon in a.HORIZONS:
            q=a.schedule(days,registered,horizon)
            self.assertFalse(q["activated"])
            self.assertFalse(q["official_calendar_verified"])
            self.assertEqual(q["calendar_sha256"],a.digest([d.isoformat() for d in days]))
            rows=q["candidate_schedule"]
            self.assertEqual(len(rows),len(range(0,len(days)-horizon,horizon+1)))
            for j,r in enumerate(rows):
                i=j*(horizon+1)
                self.assertEqual(r["signal_date"],days[i].isoformat())
                self.assertEqual(r["entry_date"],days[i+1].isoformat())
                self.assertEqual(r["endpoint_date"],days[i+horizon].isoformat())
            self.assertTrue(all(x["endpoint_date"]<y["signal_date"] for x,y in zip(rows,rows[1:])))

    def test_schedule_rejects_past_duplicate_and_unsorted(self):
        days=calendar();registered=datetime(2026,12,5,12,tzinfo=a.TZ)
        for bad in ([registered.date()]+days,[days[0]]+days,list(reversed(days)),
            [date(2026,12,6)]+days,days[:5]):
            with self.assertRaises(ValueError):a.schedule(bad,registered,5)
        for badtime in (datetime(2026,12,5),datetime(2026,11,26,tzinfo=a.TZ)):
            with self.assertRaises(ValueError):a.schedule(days,badtime,5)
        for horizon in (1,True,20.0):
            with self.assertRaises(ValueError):a.schedule(days,registered,horizon)

    def test_protocol_hash_sensitive_and_no_actual_outcomes(self):
        p=a.protocol();q=deepcopy(p);q["primary_comparison_slippage_bps"]=10
        self.assertNotEqual(a.digest(p),a.digest(q))
        self.assertTrue(p["no_retroactive_predictions"])
        self.assertTrue(p["no_parameter_changes_during_evaluation"])
        self.assertEqual(p["missing_selected_outcome"],"window_net_unknown_no_imputation")
        self.assertEqual(p["excluded_symbols"],["1589","1808"])
        self.assertTrue(p["dynamic_open_marks_not_realized"])
        self.assertIn("independent_timestamp_receipt",p["required_preoutcome_envelope"])

if __name__=="__main__":unittest.main()
