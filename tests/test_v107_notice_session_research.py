import unittest
from datetime import date,timedelta
from scripts import v107_notice_session_research as v

CAL=[(date(2024,6,1)+timedelta(days=i)).isoformat() for i in range(65)
     if (date(2024,6,1)+timedelta(days=i)).weekday()<5]

def notice(d="2024-06-03",kind="disposition",stock="2330",market="twse",variants=None):
    if variants is None:
        variants=[dict.fromkeys(v.MEASURES)|{"scheduled_start":"2024-06-05","scheduled_end":"2024-06-07","matching_minutes_candidate":5}] if kind=="disposition" else [{"reason":"test"}]
    return {"market":market,"kind":kind,"stock_id":stock,"announcement_date":d,
        "identity_sha256":v.e.digest((market,kind,stock,d)),"historical_available_at":None,
        "status":"MULTIPLE_VARIANTS_REVIEW" if len(variants)>1 else "RETROSPECTIVE_CANDIDATE",
        "variants":[{"payload":p,"payload_sha256":v.e.digest(p),"observations":[{"job":"test"}]} for p in variants],
        "historical_roster_verified":False,"model_admitted":False}

def rows(*events):
    return {r["date"]:r for r in v.build(CAL,list(events))}

class NoticeSession(unittest.TestCase):
    def test_lag_and_pending(self):
        a=rows(notice())
        self.assertNotIn("2024-06-03",a)
        self.assertEqual(a["2024-06-04"]["state"],"ANNOUNCED_PENDING_SCHEDULE")
        self.assertEqual(a["2024-06-05"]["state"],"SCHEDULED_DISPOSITION_CANDIDATE")
    def test_elapsed_and_remaining(self):
        a=rows(notice())
        self.assertEqual(a["2024-06-05"]["active_schedule_candidates"][0]["remaining_reference_sessions"],2)
        self.assertEqual(a["2024-06-07"]["active_schedule_candidates"][0]["elapsed_reference_sessions"],3)
        self.assertEqual(a["2024-06-07"]["active_schedule_candidates"][0]["remaining_reference_sessions"],0)
    def test_post_scheduled_not_actual(self):
        a=rows(notice());x=a["2024-06-10"]
        self.assertEqual(x["state"],"POST_SCHEDULE_OBSERVATION")
        self.assertEqual(x["post_schedule_candidates"][0]["sessions_after_scheduled_end"],1)
        self.assertIsNone(x["actual_trading_status"])
        self.assertIsNone(x["historical_available_at"])
        self.assertFalse(x["model_admitted"])
        self.assertNotIn(CAL[CAL.index("2024-06-10")+20],a)
    def test_attention_window(self):
        a=rows(notice(kind="attention"),notice(d="2024-06-04",kind="attention"))
        self.assertEqual(a["2024-06-04"]["observed_attention_dates_20"],1)
        self.assertEqual(a["2024-06-05"]["observed_attention_dates_20"],2)
        i=CAL.index("2024-06-04")
        self.assertEqual(a[CAL[i+20]]["observed_attention_dates_20"],1)
        self.assertNotIn(CAL[i+21],a)
    def test_absence_unknown(self):
        self.assertEqual(rows(),{})
        self.assertIsNone(rows(notice())["2024-06-05"]["observed_attention_dates_20"])
    def test_same_period_consensus(self):
        n=notice();p=n["variants"][0]["payload"]
        a=rows(notice(variants=[p,p|{"remarks":"other"}]))
        self.assertEqual(a["2024-06-05"]["measure_candidates"]["matching_minutes_candidate"],5)
    def test_measure_disagreement(self):
        p=notice()["variants"][0]["payload"]
        a=rows(notice(variants=[p,p|{"matching_minutes_candidate":20}]))
        x=a["2024-06-05"]
        self.assertIsNone(x["measure_candidates"]["matching_minutes_candidate"])
        self.assertIn("matching_minutes_candidate",x["active_schedule_candidates"][0]["conflicting_measure_fields"])
    def test_interval_conflict(self):
        p=notice()["variants"][0]["payload"]
        a=rows(notice(variants=[p,p|{"scheduled_end":"2024-06-10"}]))
        self.assertEqual(a["2024-06-05"]["state"],"SCHEDULE_CONFLICT_REVIEW")
        self.assertIsNone(a["2024-06-05"]["measure_candidates"]["matching_minutes_candidate"])
    def test_overlapping_schedules(self):
        a=rows(notice(),notice(d="2024-06-04"))
        self.assertEqual(a["2024-06-05"]["state"],"OVERLAPPING_SCHEDULE_CANDIDATES")
        self.assertIsNone(a["2024-06-05"]["measure_candidates"]["matching_minutes_candidate"])
    def test_calendar_boundaries(self):
        p=notice()["variants"][0]["payload"]
        a=rows(notice(d="2024-05-29",variants=[p|{"scheduled_start":"2024-05-30","scheduled_end":"2024-09-01"}]))
        self.assertIsNone(a[CAL[0]]["active_schedule_candidates"][0]["elapsed_reference_sessions"])
        self.assertIsNone(a[CAL[-1]]["active_schedule_candidates"][0]["remaining_reference_sessions"])
    def test_integrity_and_duplicate(self):
        n=notice()
        with self.assertRaisesRegex(ValueError,"DUPLICATE_GROUP"):rows(n,n)
        with self.assertRaisesRegex(ValueError,"ADMISSION"):rows(n|{"model_admitted":True})
        with self.assertRaisesRegex(ValueError,"IDENTITY_HASH"):rows(n|{"identity_sha256":"x"})
        n["variants"][0]["payload"]["matching_minutes_candidate"]=20
        with self.assertRaisesRegex(ValueError,"VARIANT_HASH"):rows(n)
    def test_market_separation_and_no_future_notice(self):
        a=list(v.build(CAL,[notice(),notice(kind="attention",market="tpex"),notice(d="2024-06-06",kind="attention")]))
        tw=next(x for x in a if x["market"]=="twse" and x["date"]=="2024-06-05")
        tp=next(x for x in a if x["market"]=="tpex" and x["date"]=="2024-06-05")
        self.assertIsNone(tw["observed_attention_dates_20"])
        self.assertEqual(tp["observed_attention_dates_20"],1)
        self.assertEqual(tp["state"],"ATTENTION_OBSERVED_LOOKBACK")

if __name__=="__main__":unittest.main()
