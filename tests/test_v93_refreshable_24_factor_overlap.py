import unittest
from scripts import v93_refreshable_24_factor_overlap as v
from tests.test_v89_credit_history_quality import rows, jobs, R, D, E, F

def receipts():
    return {m+"/"+k:{"sha256":"0"*64,"captured_at_utc":"2026-12-02T00:00:00+00:00","origin":"TEST"}
            for m in v.V88.MARKETS for k in v.V88.KINDS}

def make(cal,ds,targets,changed=None):
    def loader(d):
        r=rows()
        if d==changed:
            r["twse","credit"]["2330"]["previous_margin"]=9
        return r,receipts()
    return v.refresh(cal,jobs(ds),loader,R,targets)

class Refresh(unittest.TestCase):
    def test_exact_next_session(self):
        c,a=make([D,E,F],[D],{D:(E,2)})
        self.assertEqual(set(c),{E})
        self.assertEqual(len(c[E]),2)
        self.assertEqual(a["source_totals"]["lagged_complete9_stock_days"],2)
    def test_non_target_still_audited(self):
        c,a=make([D,E,F],[D,E],{D:(E,2)})
        self.assertEqual(set(c),{E})
        self.assertEqual(a["source_totals"]["complete_source_dates"],2)
        self.assertEqual(a["source_totals"]["candidate_stock_days"],4)
        self.assertEqual(a["source_totals"]["receipts_timing_checked"],8)
        self.assertEqual(a["source_totals"]["receipts_observed_by_cutoff"],0)
    def test_future_change_does_not_change_previous_features(self):
        c,a=make([D,E,F],[D,E],{D:(E,2),E:(F,2)})
        b,q=make([D,E,F],[D,E],{D:(E,2),E:(F,2)},E)
        self.assertEqual(c[E],b[E])
        self.assertEqual(b[F]["twse","2330"][:5],(None,)*5)
        self.assertEqual(sum(q["future_mask_recovered_numeric"].values()),5)
    def test_gap_not_used_as_previous_session(self):
        c,a=make([D,E,F],[D,F],{D:(E,2)},F)
        self.assertEqual(a["transition_counts"],{})
        self.assertFalse(a["daily_source_audit"][-1]["previous_reference_checked"])
        self.assertIsNone(a["daily_source_audit"][-1]["signal_date"])
    def test_target_date_mismatch(self):
        with self.assertRaisesRegex(ValueError,"TARGET_LAG"):
            make([D,E,F],[D],{D:(F,2)})
    def test_partial_day_not_admitted(self):
        j=jobs([D])
        j.remove((D,"twse","credit"))
        r=rows()
        r.pop(("twse","credit"))
        c,a=v.refresh([D,E,F],j,lambda d:(r,receipts()),R,{D:(E,2)})
        self.assertEqual(c,{})
        self.assertEqual(a["partial_dates"],1)
    def test_baseline_parity_ignores_empty_cohorts(self):
        self.assertEqual(v.base_counts([{"date":D,"market":"twse","base15":2},
                                        {"date":D,"market":"tpex","base15":0}]),{(D,"twse"):2})
    def test_duplicate_empty_cohort_rejected(self):
        r={"date":D,"market":"twse","base15":0}
        with self.assertRaisesRegex(ValueError,"DUPLICATE_BASE_DATE_MARKET"):
            v.base_counts([r,r])

if __name__=="__main__":
    unittest.main()
