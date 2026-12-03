import unittest
from datetime import date,timedelta
from scripts import v105_disposition_regime_research as v

CAL=[(date(2024,1,1)+timedelta(days=i)).isoformat() for i in range(50)]
def ts(i,h="08:00"):
    return CAL[i]+"T"+h+":00+08:00"
def notice(**kw):
    return dict(market="twse",stock_id="2330",notice_id="a",kind="disposition",
        announced_at=ts(19,"18:00"),available_at=ts(19,"18:00"),
        start=CAL[20],end=CAL[24],cancelled=False,matching_minutes=5,
        precollection=True,credit_restricted=None,source="synthetic",reason="test")|kw
def cov():
    return [dict(market="twse",kind=k,session=d,available_at=ts(i),
                 complete=True,source="synthetic") for i,d in enumerate(CAL)
            for k in ("attention","disposition")]
def snap(i,ns=(),cs=(),cutoff=None):
    return v.snapshot(CAL,"twse","2330",CAL[i],cutoff or ts(i),ns,cs)
def signal(i,regime="CONTINUATION_BREAKOUT_CANDIDATE"):
    return dict(market="twse",stock_id="2330",as_of=CAL[i],regime=regime,
                structural_stop=90,entry_cap=120)
def guard(i,ns=(),cs=(),regime="CONTINUATION_BREAKOUT_CANDIDATE"):
    hist=[snap(j,ns,cs) for j in range(max(0,i-20),i+1)]
    return v.guard_signal(signal(i,regime),hist[-1],hist,CAL)

class Disposition(unittest.TestCase):
    def test_unknown_not_normal(self):
        a=snap(20)
        self.assertEqual(a["state"],"UNKNOWN")
        self.assertIsNone(a["attention"])
        self.assertEqual(snap(20,cs=cov())["state"],"NORMAL_DISPOSITION_STATUS")
    def test_active_and_scheduled_days(self):
        a=snap(21,[notice()])
        self.assertEqual(a["state"],"DISPOSITION")
        self.assertEqual(a["measures"]["elapsed_scheduled_sessions"],2)
        self.assertEqual(a["measures"]["remaining_scheduled_sessions"],3)
        self.assertEqual(a["measures"]["matching_minutes"],5)
        self.assertIsNone(a["measures"]["credit_restricted"])
    def test_late_availability(self):
        n=notice(available_at=ts(21))
        self.assertEqual(snap(20,[n])["state"],"UNKNOWN")
        self.assertEqual(snap(21,[n])["state"],"DISPOSITION")
    def test_revision_no_future_leak(self):
        a=notice()
        b=notice(announced_at=ts(22,"18:00"),available_at=ts(22,"18:00"),end=CAL[28],matching_minutes=20)
        self.assertEqual(snap(22,[b,a])["measures"]["matching_minutes"],5)
        self.assertEqual(snap(23,[b,a])["measures"]["remaining_scheduled_sessions"],5)
    def test_cancellation_visible_only(self):
        b=notice(announced_at=ts(22,"18:00"),available_at=ts(22,"18:00"),cancelled=True)
        self.assertEqual(snap(22,[notice(),b],cov())["state"],"DISPOSITION")
        self.assertEqual(snap(23,[notice(),b],cov())["state"],"NORMAL_DISPOSITION_STATUS")
    def test_overlapping_notices(self):
        a=snap(21,[notice(),notice(notice_id="b")])
        self.assertTrue(a["overlap_requires_review"])
        self.assertIsNone(a["measures"])
    def test_attention_count_needs_coverage(self):
        n=notice(kind="attention",start=CAL[19],end=CAL[19])
        self.assertIsNone(snap(20,[n])["attention_days20"])
        self.assertEqual(snap(20,[n],cov())["attention_days20"],1)
    def test_recovery_needs_coverage(self):
        self.assertEqual(snap(26,[notice()],cov())["scheduled_recovery_sessions"],2)
        self.assertIsNone(snap(26,[notice()])["scheduled_recovery_sessions"])
    def test_risk_block_and_exit_preserved(self):
        a=guard(21,[notice()],cov())
        self.assertTrue(a["new_risk_blocked"])
        self.assertEqual(a["regime"],"UPTREND_UNCONFIRMED")
        b=guard(21,[notice()],cov(),"STRUCTURAL_REVERSAL_RISK")
        self.assertEqual(b["regime"],"STRUCTURAL_REVERSAL_RISK")
        self.assertFalse(b["disposition_alone_forces_exit"])
    def test_pullback_volume_contamination(self):
        a=guard(25,[notice()],cov(),"NORMAL_PULLBACK_CANDIDATE")
        self.assertEqual(a["regime"],"UPTREND_UNCONFIRMED")
        self.assertTrue(a["volume_confirmation_requires_review"])
    def test_prior20_includes_all_sessions(self):
        self.assertTrue(guard(44,[notice()],cov())["new_risk_blocked"])
        self.assertFalse(guard(45,[notice()],cov())["new_risk_blocked"])
    def test_unknown_history_blocks(self):
        self.assertTrue(guard(30)["new_risk_blocked"])
        self.assertTrue(guard(5,cs=cov())["new_risk_blocked"])
    def test_fill_gates(self):
        row={"date":CAL[21],"assumed_fillable":True}
        for ns,cs,want in (([notice()],cov(),False),((),(),False),((),cov(),True)):
            self.assertEqual(v.guard_fill(row,snap(21,ns,cs),market="twse",stock_id="2330")["assumed_fillable"],want)
        with self.assertRaisesRegex(ValueError,"FILL_STATUS_AFTER_OPEN"):
            v.guard_fill(row,snap(21,cs=cov(),cutoff=ts(21,"13:30")),market="twse",stock_id="2330")
    def test_identity_and_revision_conflict(self):
        with self.assertRaisesRegex(ValueError,"NOTICE_IDENTITY"):
            snap(21,[notice(stock_id="2317")])
        with self.assertRaisesRegex(ValueError,"REVISION_CONFLICT"):
            snap(21,[notice(),notice(matching_minutes=20)])
    def test_no_release(self):
        a=snap(21,[notice()],cov())
        self.assertFalse(a["source_authenticity_verified"])
        self.assertFalse(a["trade_authorized"])
        self.assertEqual(a["model_release"],"BLOCKED")

if __name__=="__main__":
    unittest.main()
