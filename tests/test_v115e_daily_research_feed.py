import unittest
from pathlib import Path
from unittest.mock import patch
from scripts import v115e_daily_research_feed as e

DAY="2026-12-07"

def signals():
    out=[]
    for market in ("twse","tpex"):
        for horizon in (5,20):
            rows=[{"stock_id":"2330","rank":1,"score":0.2},
                {"stock_id":"2331","rank":2,"score":0.1}]
            out.append({"market":market,"signal_date":DAY,"horizon":horizon,
                "cohort_rows":10,"selection_count":2,"selected":rows,
                "selected_sha256":e.b.g.digest(rows),"primary_stride_arm":False})
    return out

class Daily(unittest.TestCase):
    def test_selected_scope(self):
        r=e.selected_groups(signals(),DAY)
        self.assertEqual(len(r),4)
        self.assertEqual(sum(len(g["selected"]) for g in r),8)
        self.assertEqual(sum(g["cohort_rows"] for g in r),40)
        with self.assertRaises(ValueError):e.selected_groups(signals(),"2026-12-08")

    def test_tamper_exclusion_and_rank(self):
        for field,value in (("rank",2),("stock_id","1589"),("score",-1)):
            z=signals();z[0]["selected"][0][field]=value
            with self.assertRaises(ValueError):e.selected_groups(z,DAY)
            z[0]["selected_sha256"]=e.b.g.digest(z[0]["selected"])
            with self.assertRaises(ValueError):e.selected_groups(z,DAY)

    def test_waiting_partial_and_lock_never_load(self):
        for status in ("WAITING_SCHEDULE","LOCK_PRESENT_REVIEW","PARTIAL_OR_UNPUBLISHED_DAY_REVIEW"):
            with patch.object(e.m,"parent"),patch.object(e.m,"progress",return_value={
                "status":status,"latest_marker_date":None}),patch.object(e.b,"read_pinned") as read:
                r=e.read_daily(Path("unused"))
                self.assertEqual(r["status"],status)
                self.assertFalse(r["local_integrity_verified"])
                self.assertFalse(r["trade_authorized"])
                self.assertEqual(r["selected_groups"],[])
                read.assert_not_called()

    def test_integrity_failure(self):
        with patch.object(e.m,"parent",side_effect=ValueError("bad hash")):
            r=e.read_daily(Path("unused"))
        self.assertEqual(r["status"],"INTEGRITY_REVIEW")
        self.assertFalse(r["authenticated_checkpoint_verified"])
        self.assertEqual(r["daily_windows"],[])

    def test_verified_daily_projection_and_drift(self):
        rows=signals()
        safety={"actual_fills":0,"settled_paths":0,"profitability_verified":False,
            "trade_authorized":False,"model_release":"BLOCKED"}
        pins={"state":"state","capture":"capture","historical_ledger":"hist","signal_ledger":"sig"}
        historical={"research_windows":20,"selected_paths":2856,"windows":[]}
        daily={"research_windows":4,"selected_paths":8,"windows":[]}
        r={**safety,"date":DAY,"bundle_complete":True,"status":"V113H8_DATED_RESEARCH_BUNDLE_COMPLETE",
            "prospective_protocol_activated":False,"stage_pins":pins,"historical":historical,
            "daily_signals":daily,"new_research_score_rows":40,"new_research_feature_rows":20,"new_research_paths":8}
        common={**safety,"date":DAY,"state_marker_sha256":"state","source_capture_sha256":"capture"}
        hist={**common,"kind":"V113H6_HISTORICAL_LEDGER_SCENARIOS_ONLY","windows":[],
            "windows_sha256":e.b.g.digest([])}
        sig={**common,"kind":"V113H7_DAILY_DIAGNOSTIC_ONLY","books":[],
            "books_sha256":e.b.g.digest([]),"prospective_protocol_activated":False,
            "historical_ledger_sha256":"hist","new_signals":rows}
        health={"status":"WAITING_SCHEDULE","latest_marker_date":DAY,"completed_marker_sessions":1}
        for drift in (False,True):
            after={**health,"completed_marker_sessions":2 if drift else 1}
            with patch.object(e.m,"parent"),patch.object(e.m,"progress",side_effect=[health,after]), \
                patch.object(e.m,"safe_file",side_effect=lambda p,root:p), \
                patch.object(e.b.f,"file_sha",return_value="pin"), \
                patch.object(e.b,"read_pinned",side_effect=[r,hist,sig]), \
                patch.object(e.b,"summarize",side_effect=[historical,daily]):
                result=e.read_daily(Path("unused"))
                self.assertIs(result["local_integrity_verified"],not drift)
                self.assertFalse(result["authenticated_checkpoint_verified"])
                self.assertEqual(len(result["selected_groups"]),0 if drift else 4)

    def test_asset(self):
        html=e.ASSET.read_text(encoding="utf-8")
        self.assertIn("initDaily()",html)
        self.assertIn("每日研究更新",html)
        self.assertIn("歷史基準模擬持倉",html)
        self.assertNotIn("innerHTML",html)

if __name__=="__main__":unittest.main()
