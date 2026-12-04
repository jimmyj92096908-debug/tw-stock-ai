import unittest
from datetime import date,timedelta
from decimal import Decimal as D
from unittest.mock import patch
from scripts import v107_matched_notice_trend_study as v

CAL=[(date(2024,1,1)+timedelta(days=i)).isoformat() for i in range(200)]
ST="ATTENTION_OBSERVED_LOOKBACK"
A=("twse","2330");B=("twse","2331");C=("twse","2332")

def prices(rising=False):
    return {d:(c,c+2,c-2,c,1000) for i,d in enumerate(CAL)
            for c in [100+i if rising else 100]}

def study(anchors=None,observed=None):
    return v.Study(CAL,anchors or {A:[(65,ST)]},observed or {A:{65}})

class MatchedNotice(unittest.TestCase):
    def test_bucket_boundaries(self):
        self.assertEqual(v.bucket(-10,100,v.MOMENTUM),1)
        self.assertEqual(v.bucket(0,100,v.MOMENTUM),2)
        self.assertEqual(v.bucket(25,100,v.MOMENTUM),4)
    def test_feature_past_only(self):
        p=prices(True)
        x=v.History(CAL,p).feature(65)
        self.assertEqual(x[0],"COMPLETE")
        self.assertEqual(x[1][0],"BULLISH_ALIGNMENT")
        p[CAL[66]]=(1000,1000,1000,1000,999999)
        self.assertEqual(v.History(CAL,p).feature(65),x)
    def test_flat_and_volume(self):
        x=v.History(CAL,prices()).feature(65)
        self.assertEqual(x,("COMPLETE",("OTHER_ALIGNMENT",2,1,1)))
        p=prices()
        for d in CAL[61:66]:p[d]=(100,102,98,100,3000)
        self.assertEqual(v.History(CAL,p).feature(65)[1][-1],3)
    def test_missing_history_and_boundary(self):
        p=prices();del p[CAL[10]]
        h=v.History(CAL,p)
        self.assertEqual(h.feature(63),("LEFT_CENSORED",None))
        self.assertEqual(h.feature(65),("MISSING_HISTORY",None))
    def test_unknown_volume(self):
        p={d:(100,102,98,100,0) for d in CAL}
        self.assertEqual(v.History(CAL,p).feature(65),("UNKNOWN_VOLUME_BASE",None))
    def test_same_market_date_and_feature(self):
        s=study();s.issuer(A,prices(),());s.freeze()
        s.comparator(("tpex","2331"),prices(),())
        s.comparator(A,prices(),())
        s.comparator(B,prices(True),())
        self.assertEqual(s.controls,{})
        s.comparator(B,prices(),())
        self.assertEqual(len(s.controls),1)
        self.assertEqual(next(iter(s.controls.values()))[1],B)
    def test_future_notice_not_filter(self):
        s=study(observed={A:{65},B:{66}})
        s.issuer(A,prices(),());s.freeze();s.comparator(B,prices(),())
        self.assertEqual(len(s.controls),1)
    def test_missing_future_no_replacement(self):
        s=study();s.issuer(A,prices(),());s.freeze()
        p=prices();del p[CAL[66]]
        with patch.object(v,"rank",side_effect=lambda ident,day: "a" if ident==B else "b"):
            s.comparator(C,prices(),());s.comparator(B,p,())
            s.comparator(C,prices(),())
        c=next(iter(s.controls.values()))
        self.assertEqual(c[1],B)
        self.assertEqual(c[2][60],("MISSING_OUTCOME",None))
    def test_pair_delta_and_action_partition(self):
        p=prices();p[CAL[125]]=(100,125,98,120,1000)
        t=v.outcomes(CAL,p,65,{CAL[5]})
        c=v.outcomes(CAL,prices(),65,())
        x=v.PairStats();x.add(t[60],c[60])
        a=x.result()
        self.assertEqual(D(a["mean_delta_raw_return"]),D(".2"))
        self.assertIsNone(a["mean_no_observed_action_delta_return"])
        self.assertEqual(a["counts"]["complete_pairs"],1)
    def test_no_complete_pair(self):
        a=v.PairStats()
        a.add(("RIGHT_CENSORED",None),("COMPLETE",{}))
        self.assertEqual(a.result()["counts"]["matched_pairs"],1)
        self.assertIsNone(a.result()["mean_delta_raw_return"])
    def test_phase_guards(self):
        s=study()
        with self.assertRaisesRegex(ValueError,"EVENT_PHASE_NOT_FROZEN"):s.comparator(B,prices(),())
        s.issuer(A,prices(),());s.freeze()
        with self.assertRaisesRegex(ValueError,"EVENT_PHASE_CLOSED"):s.issuer(A,prices(),())
    def test_conservation_unmatched_and_reuse(self):
        s=study(anchors={A:[(65,ST)],C:[(65,ST)],("twse","2333"):[(65,ST)]},observed={A:{65},C:{65}})
        s.issuer(A,prices(),());s.issuer(C,prices(),());s.freeze()
        s.comparator(B,prices(),())
        with patch.object(v,"ANCHORS",{ST:3}):
            r=s.result();self.assertEqual(r,s.result())
        self.assertEqual(r["matched_pairs_by_state"],{ST:2})
        self.assertEqual(r["prehistory_status_by_state"][ST]["ISSUER_NOT_IN_SNAPSHOT"],1)
        self.assertEqual(r["maximum_comparator_reuse"],2)
        self.assertEqual(r["unique_comparator_issuer_dates"],1)
    def test_unmatched_feature_bucket(self):
        s=study();s.issuer(A,prices(),());s.freeze()
        with patch.object(v,"ANCHORS",{ST:1}):r=s.result()
        self.assertEqual(r["no_comparator_by_state"],{ST:1})
        self.assertEqual(r["results"],[])

if __name__=="__main__":unittest.main()
