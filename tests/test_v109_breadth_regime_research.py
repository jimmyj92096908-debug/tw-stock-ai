import unittest
from copy import deepcopy
from datetime import date,timedelta
from pathlib import Path
from unittest.mock import patch
from scripts import v109_breadth_regime_research as v

def sample(n=100,positive=65,day="2024-01-02",mask=100,observed=100):
    row={"market":"twse","date":day,"observed_bars":observed,"positive_volume_bars":observed,"windows":{}}
    for w in v.WINDOWS:
        keys=("advance","decline","unchanged") if w=="1" else ("above_ma","below_ma","at_ma")
        x={"eligible":n,keys[0]:positive,keys[1]:n-positive,keys[2]:0,"percent_"+keys[0]:v.pct(positive,n)}
        p=positive*mask//n if n else 0
        y={"eligible":mask,keys[0]:p,keys[1]:mask-p,keys[2]:0,"percent_"+keys[0]:v.pct(p,mask)}
        if w!="1":
            x.update(new_close_high=0,new_close_low=0);y.update(new_close_high=0,new_close_low=0)
        row["windows"][w]={"raw":x,"no_observed_action":y}
    return row

class Regime(unittest.TestCase):
    def test_pin(self):
        self.assertRegex(v.PARENT_SHA,r"^[0-9a-f]{64}$")
        with patch.object(v.p,"read_bounded",return_value=b"{}"),self.assertRaisesRegex(ValueError,"V109A_PARENT_SHA"):
            v.gate(Path("."))
    def test_state_thresholds(self):
        for p,s in ((60,"BROAD_STRENGTH"),(40,"BROAD_WEAKNESS"),(50,"MIXED")):
            x=v.classify([sample(positive=p)])[0]
            self.assertEqual(x["variants"]["raw"]["state"],s)
            self.assertEqual(x["comparison"],"AGREE")
    def test_inadequate_count(self):
        x=v.classify([sample(n=99,positive=60,mask=99,observed=99)])[0]
        self.assertEqual(x["variants"]["raw"]["state"],"INSUFFICIENT")
        self.assertEqual(x["variants"]["raw"]["state_streak"],0)
    def test_raw_share(self):
        x=v.features(sample(n=100,observed=126),"raw")
        self.assertFalse(x["20"]["sufficient_for_research"])
    def test_mask_share(self):
        x=v.classify([sample(n=200,positive=120,mask=150,observed=200)])[0]
        self.assertEqual(x["comparison"],"INSUFFICIENT")
        self.assertEqual(x["variants"]["raw"]["state"],"BROAD_STRENGTH")
    def test_mask_boundary(self):
        x=v.features(sample(n=200,positive=120,mask=160,observed=250),"no_observed_action")
        self.assertTrue(x["20"]["sufficient_for_research"])
    def test_ma120_not_state_gate(self):
        x=sample(n=200,positive=120,mask=200,observed=200)
        x["windows"]["120"]=sample(n=200,positive=120,mask=50,observed=200)["windows"]["120"]
        y=v.classify([x])[0]
        self.assertEqual(y["comparison"],"AGREE")
        self.assertIsNone(y["variants"]["no_observed_action"]["features"]["120"]["positive_percent"])
    def test_direction_and_prefix(self):
        rows=[sample(positive=p,day=(date(2024,1,1)+timedelta(days=j)).isoformat()) for j,p in enumerate((60,60,60,60,60,65,55))]
        x=v.classify(rows)
        self.assertEqual(x[4]["variants"]["raw"]["direction"],"UNKNOWN")
        self.assertEqual(x[5]["variants"]["raw"]["direction"],"IMPROVING")
        self.assertEqual(x[5]["variants"]["raw"]["state_streak"],6)
        self.assertEqual(x[6]["variants"]["raw"]["direction"],"DETERIORATING")
        self.assertEqual(x[6]["variants"]["raw"]["state_streak"],1)
        self.assertEqual(x[:6],v.classify(rows[:6]))
    def test_intermediate_gap(self):
        rows=[sample() for _ in range(6)]
        rows[2]=sample(n=90,positive=60,mask=90,observed=90)
        x=v.classify(rows)
        self.assertEqual(x[-1]["variants"]["raw"]["direction"],"UNKNOWN")
        self.assertEqual(x[-1]["variants"]["raw"]["state_streak"],3)
    def test_validation(self):
        x=sample()
        self.assertEqual(v.validate(x),x)
        for key,val,code in (("eligible",101,"COUNT_PARITY"),("percent_above_ma",0,"PERCENT_PARITY"),("new_close_high",101,"EXTREMA_PARITY")):
            y=deepcopy(x);y["windows"]["20"]["raw"][key]=val
            with self.assertRaisesRegex(ValueError,code):v.validate(y)
    def test_mask_subset(self):
        x=sample(n=200,positive=120,mask=160,observed=200)
        x["windows"]["20"]["no_observed_action"].update(above_ma=121,below_ma=39,percent_above_ma=75.625)
        with self.assertRaisesRegex(ValueError,"MASK_SUBSET"):v.validate(x)

if __name__=="__main__":unittest.main()
