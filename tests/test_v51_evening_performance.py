import unittest
from datetime import datetime,timezone
from pathlib import Path
import tempfile
from scripts import v51_evening_recovery as e
from scripts import v51_performance_center as p
from scripts.v51_mops_risk_audit import summarize

class EveningAndPerformance(unittest.TestCase):
    def test_time_gate_and_preserve(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)
            for n in (e.SEED,e.CHIP,e.MANIFEST,"key"):
                (root/n).touch()
            (root/e.CALENDAR).mkdir()
            now=datetime(2026,12,1,12,30,tzinfo=timezone.utc)
            self.assertEqual(e.plan(root,root/"key",now.replace(minute=29))[0],"OUTSIDE_RETRY_WINDOW")
            status,args=e.plan(root,root/"key",now)
            self.assertEqual(status,"READY")
            self.assertIn("--retry-institutional",args)
            (root/e.OUTPUT).with_suffix("").mkdir()
            self.assertEqual(e.plan(root,root/"key",now)[0],"INCOMPLETE_ATTEMPT_PRESERVED")
            (root/e.OUTPUT).touch()
            self.assertEqual(e.plan(root,root/"key",now)[0],"EXISTING_REPORT_NO_RETRY")
            (root/e.MARKER).touch()
            self.assertEqual(e.plan(root,root/"key",now)[0],"MARKER_EXISTS_VERIFY_OFFLINE")

    def fixture(self):
        r={"status":"PAIRED_CASH_OVERLAY_RISK_DIAGNOSTIC_COMPLETE","model_fit_runs":8,
           "prior_research_metrics_reproduced":True,"partial_overlay_not_total_return":True,
           "true_prospective_holdout":False,"survivorship_bias_present":True,
           "complete_window_returns_subject_to_selection_bias":True,"risk_metrics_not_actual_portfolio":True,
           "missing_windows_not_imputed":True,"benchmark_is_same_prediction_cohort_not_market_index":True,
           "cost_scenario_not_actual_execution":True,"approved_total_return_rows":0,
           "model_release":"BLOCKED","production_neon_writes":0,"line_messages_sent":0,"results":[]}
        for y in ("2025","2026"):
            for h in (5,20):
                rows=[{"signal_date":y+"-01-02","exit_date":y+"-02-03","missing_labels":0,
                       "overlay_gross":.02,"benchmark_overlay_gross":.01}]
                r["results"].append({"year":y,"horizon":h,"scheduled_windows":1,
                    "window_records":{m:[dict(x) for x in rows] for m in p.MODELS},
                    "risk_diagnostics":{m:summarize(rows,h) for m in p.MODELS},
                    "models":{m:{"complete_windows":1} for m in p.MODELS}})
        return r

    def test_recompute_and_render(self):
        rows=p.verify(self.fixture())
        self.assertEqual(len(rows),8)
        self.assertIn("歷史回測",p.render(rows))
        self.assertIn("非真實交易或前瞻績效",p.render(rows))

    def test_tampered_diagnostics_and_flags(self):
        r=self.fixture()
        r["results"][0]["risk_diagnostics"][p.MODELS[0]]["complete_windows"]=2
        with self.assertRaisesRegex(ValueError,"RISK_REPORT_PARITY"):
            p.verify(r)
        r=self.fixture()
        r["true_prospective_holdout"]=True
        with self.assertRaisesRegex(ValueError,"RISK_REPORT_FLAGS"):
            p.verify(r)

    def test_benchmark_drift(self):
        r=self.fixture()
        r["results"][0]["window_records"][p.MODELS[1]][0]["benchmark_overlay_gross"]=.03
        with self.assertRaisesRegex(ValueError,"RISK_REPORT_COHORT"):
            p.verify(r)
