import unittest
from datetime import datetime, timezone
from pathlib import Path
import tempfile
from unittest.mock import patch
from scripts import v90_lagged_credit_research as v
from tests.test_v89_credit_history_quality import rows, R, D

class LaggedCredit(unittest.TestCase):
    def test_future_only_removed(self):
        k=("twse","2330","credit")
        old={k:{"NEXT_TRANSITION_current_margin:DIFFERENT"}}
        self.assertEqual(v.past_only(old),{})
        self.assertIn(k,old)
    def test_mixed_mask_keeps_past(self):
        k=("twse","2330","credit")
        self.assertEqual(v.past_only({k:{"NEXT_TRANSITION_current_margin:DIFFERENT",
            "PREV_TRANSITION_current_short:DIFFERENT"}}),
            {k:{"PREV_TRANSITION_current_short:DIFFERENT"}})
    def test_same_day_mask_kept(self):
        k=("tpex","8937","credit")
        old={k:{"DAILY_margin_arithmetic:UNRECONCILED","CROSS_SOURCE_OTHER_DIFFERENCE"}}
        self.assertEqual(v.past_only(old),old)
    def test_unknown_reason_fails(self):
        with self.assertRaisesRegex(ValueError,"MASK_REASON"):
            v.past_only({("twse","2330","credit"):{"UNEXPECTED"}})
    def test_features_order_and_counts(self):
        values,n=v.features(rows(),{},R)
        self.assertEqual(len(values),2)
        self.assertEqual(len(n),9)
        self.assertEqual(set(n.values()),{2})
        self.assertEqual(values[0]["values"],["0.1"]*5+["0.2"]*4)
    def test_mask_does_not_impute(self):
        values,n=v.features(rows(),{("twse","2330","credit"):{"NO_PARSED_ROW"}},R)
        a=next(x for x in values if x["stock_id"]=="2330")
        self.assertEqual(a["values"],[None]*5+["0.2"]*4)
        self.assertEqual(sum(n.values()),13)
    def test_nonfinite_rejected(self):
        a=rows()
        a["twse","credit"]["2330"]["values"][0]="NaN"
        with self.assertRaisesRegex(ValueError,"FACTOR_VALUE"):
            v.features(a,{},R)
    def test_cutoff_timezone(self):
        cutoff=datetime(2020,1,2,5,30,tzinfo=timezone.utc)
        self.assertTrue(v.stamp_before("2020-01-02T13:30:00+08:00",cutoff))
        self.assertFalse(v.stamp_before("2020-01-02T13:30:01+08:00",cutoff))
        self.assertFalse(v.stamp_before("2020-01-03T00:00:00+00:00",cutoff))
    def test_naive_capture_rejected(self):
        with self.assertRaisesRegex(ValueError,"CAPTURE_TIME"):
            v.stamp_before("2020-01-02T05:00:00",datetime.now(timezone.utc))
    def test_replay_and_tamper(self):
        a=rows()
        masks,cross,arith=v.q.daily_masks(a,R)
        masks["twse","2330","credit"].add("NEXT_TRANSITION_current_margin:DIFFERENT")
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)
            key=b"k"*32
            with patch.object(v.V88,"MIN_FREE",0):
                expected=v.q.save_day(p,D,a,{},masks,cross,arith,False,True,R,key,0)
            old=v.replay_day(p,expected,D,a,{},masks,cross,arith,False,True,R,key)
            self.assertEqual(sum(old["masked_numeric"].values()),5)
            self.assertEqual(v.past_only(masks),{})
            with self.assertRaisesRegex(ValueError,"V89_REPORT_PARITY"):
                v.replay_day(p,expected,D,a,{},masks,cross,arith,False,False,R,key)
            with self.assertRaisesRegex(ValueError,"V89_MASK_PIN"):
                v.replay_day(p,{**expected,"archive_sha256":"0"*64},D,a,{},masks,cross,arith,False,True,R,key)

if __name__=="__main__":
    unittest.main()
