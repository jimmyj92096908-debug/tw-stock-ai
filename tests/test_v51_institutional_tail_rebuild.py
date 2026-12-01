import unittest
from types import SimpleNamespace
import numpy as np
from scripts.v51_institutional_tail_rebuild import tail_calendar,feature_rows,rebuild_windows,check_report,DATES

class TailRebuild(unittest.TestCase):
    def test_calendar(self):
        c=[f"2026-10-{i:02}" for i in range(1,16)]+list(DATES)+["2026-11-27"]
        self.assertEqual(tail_calendar(c),c[:-1])
        with self.assertRaises(ValueError):
            tail_calendar(c[:-1])
    def test_missing_market_dates(self):
        with self.assertRaisesRegex(ValueError,"TAIL_INPUT_INCOMPLETE"):
            rebuild_windows(None,list(range(20)),{"twse":{},"tpex":{}})
    def test_prior_report_rejected(self):
        with self.assertRaisesRegex(ValueError,"PRIOR_TAIL_DRIFT"):
            check_report({},[])
    def test_lagged_volume_and_missing(self):
        a,b,c=("twse","2330"),("tpex","6488"),("twse","2317")
        bars=np.ones((21,3),dtype=np.int64)*100
        bars[-1,2]=100000
        gap=bars.copy()
        gap[5,2]=0
        data=SimpleNamespace(calendar=list(range(21)),bars={a:bars,b:gap,c:bars})
        x=feature_rows(data,{a:[0.]*12,b:[0.]*12,c:[0.]*12},{a:(20,40,-20),b:(20,40,-20)})
        self.assertEqual(len(x),1)
        self.assertEqual(x[0][:2],a)
        self.assertEqual(x[0][2][-3:],[.01,.02,-.01])
    def test_invalid_vector(self):
        k=("twse","2330")
        c=SimpleNamespace(calendar=list(range(21)),bars={k:np.ones((21,3),dtype=np.int64)})
        with self.assertRaisesRegex(ValueError,"FEATURE_VECTOR"):
            feature_rows(c,{k:[float("nan")]*12},{k:(1,2,3)})
