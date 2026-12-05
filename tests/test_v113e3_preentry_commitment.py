import unittest
from datetime import datetime,timezone
from scripts import v113e3_preentry_commitment as x

NOW=datetime(2026,12,5,4,tzinfo=timezone.utc)
NONCE="a"*64

def fixture():
    windows=[]
    core=[]
    for m,h,n,k in x.KEYS:
        scores=[{"stock_id":str(2000+i),"score":float(n-i),
            "rank":i+1,"research_top20":i<k} for i in range(n)]
        g={"market":m,"date":x.e.ASOF,"cohort_rows":n,
            "source_feature_sha256":"b"*64,"scores":{str(h):scores}}
        w=x.e.plan_window(g,h,x.d.DATES)
        windows.append(w)
        rows=[{"stock_id":r["stock_id"],"rank":r["rank"],
            "entry_open_units":None,"endpoint_close_units":None,
            "scenario_net_returns":None,"actual_fill_verified":False,
            "status":"ENTRY_SESSION_NOT_OBSERVED"} for r in w["selected"]]
        core.append({"market":m,"signal_date":x.e.ASOF,"horizon":h,
            "selected_sha256":w["selected_sha256"],"path_count":k,
            "counts":{"ENTRY_SESSION_NOT_OBSERVED":k},"observed_holding_sessions":0,
            "entry_date_candidate":None,"endpoint_date_candidate":None,
            "settled":False,"net_return":None,"rows":rows,"rows_sha256":x.v.a.digest(rows)})
    windows=[{"signal_date":x.d.DATES[0]} for _ in range(16)]+windows
    r={"status":"V113E_HISTORICAL_SETTLEMENT_REGISTRY_READY","observation_cutoff":x.e.ASOF,
        "windows":windows,"windows_sha256":x.v.a.digest(windows),"selected_research_paths":2856}
    c={"status":"V113E2_FIXED_HORIZON_CORE_PENDING_AUDIT_COMPLETE","exact_evidence_replay":True,
        "observation_cutoff":x.e.ASOF,"windows":core,"windows_sha256":x.v.a.digest(core),
        "counts":{"PENDING_ENDPOINT":2283,"ENTRY_SESSION_NOT_OBSERVED":566,
                  "OBSERVED_ACTION_REVIEW":5,"OBSERVED_QUOTE_GAP_REVIEW":2},
        "settled_paths":0,"scenario_complete_paths":0,"profitability_verified":False,"model_release":"BLOCKED"}
    return r,c

class Commitment(unittest.TestCase):
    def test_latest_selection_and_no_promotion(self):
        r,c=fixture();out=x.build(r,c,NOW,NONCE)
        self.assertEqual(out["selected_paths"],566)
        self.assertEqual(out["window_count"],4)
        self.assertEqual(out["primary_stride_windows"],0)
        self.assertTrue(out["historical_primary_arm_unchanged"])
        self.assertEqual(out["signal_generation_kind"],"HISTORICAL_RECONSTRUCTION")
        self.assertFalse(out["independent_timestamp_verified"])
        self.assertFalse(out["prospective_protocol_activated"])
        self.assertEqual(out["model_release"],"BLOCKED")
        self.assertEqual(out["selected_windows_sha256"],x.v.a.digest(out["selected_windows"]))

    def test_time_boundaries_and_timezone(self):
        self.assertEqual(x.declared_time(NOW),"2026-12-05T12:00:00.000000+08:00")
        self.assertEqual(x.declared_time(x.START),"2026-12-05T00:00:00.000000+08:00")
        for t in (x.DEADLINE,x.START-x.timedelta(seconds=1)):
            with self.assertRaisesRegex(ValueError,"LOCAL_COMMITMENT_WINDOW_CLOSED"):
                x.declared_time(t)
        with self.assertRaisesRegex(ValueError,"LOCAL_TIMEZONE"):
            x.declared_time(NOW.replace(tzinfo=None))

    def test_nonce_changes_commitment(self):
        r,c=fixture()
        self.assertNotEqual(x.v.a.digest(x.build(r,c,NOW,NONCE)),
                            x.v.a.digest(x.build(r,c,NOW,"b"*64)))
        with self.assertRaisesRegex(ValueError,"NONCE_SCHEMA"):
            x.build(r,c,NOW,"bad")

    def test_registry_digest_drift(self):
        r,c=fixture();r["windows"][-1]["selected"][0]["score"]+=1
        with self.assertRaisesRegex(ValueError,"REGISTRY_SCOPE"):
            x.build(r,c,NOW,NONCE)

    def test_no_retroactive_primary_arm(self):
        r,c=fixture();r["windows"][-1]["primary_stride_arm"]=True
        r["windows_sha256"]=x.v.a.digest(r["windows"])
        with self.assertRaisesRegex(ValueError,"LATEST_PENDING_SCOPE"):
            x.build(r,c,NOW,NONCE)

    def test_entry_evidence_or_outcome_blocks(self):
        for key,value in (("entry_open_units",100),("scenario_net_returns",{"25":"0.1"}),
                          ("actual_fill_verified",True)):
            r,c=fixture();w=c["windows"][-1];w["rows"][0][key]=value
            w["rows_sha256"]=x.v.a.digest(w["rows"]);c["windows_sha256"]=x.v.a.digest(c["windows"])
            with self.assertRaisesRegex(ValueError,"CORE_LATEST_PATH"):
                x.build(r,c,NOW,NONCE)

    def test_cross_report_selection_mismatch(self):
        r,c=fixture();c["windows"][-1]["selected_sha256"]="c"*64
        c["windows_sha256"]=x.v.a.digest(c["windows"])
        with self.assertRaisesRegex(ValueError,"CORE_LATEST_SCOPE"):
            x.build(r,c,NOW,NONCE)

if __name__=="__main__":unittest.main()
