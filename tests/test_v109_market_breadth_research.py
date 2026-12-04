import unittest
from datetime import date,timedelta
from pathlib import Path
from unittest.mock import patch
from scripts import v109_market_breadth_research as v

CAL=[(date(2024,1,1)+timedelta(days=j)).isoformat() for j in range(125)]
A=("twse","1101");B=("twse","1102");C=("tpex","1799")
def bars(values,missing=()):
    return {d:(c,c,c,c,100) for j,(d,c) in enumerate(zip(CAL,values)) if j not in missing}
def row(study,market="twse",j=124):
    return next(x for x in study.result() if x["market"]==market and x["date"]==CAL[j])

class Breadth(unittest.TestCase):
    def test_pin(self):
        self.assertRegex(v.PARENT_SHA,r"^[0-9a-f]{64}$")
        with patch.object(v.p,"read_bounded",return_value=b"{}"),self.assertRaisesRegex(ValueError,"V108J_PARENT_SHA"):
            v.gate(Path("."))
    def test_advance_decline_and_equal(self):
        b=v.Breadth(CAL)
        b.issuer(A,bars(range(1,126)),set())
        b.issuer(B,bars(range(125,0,-1)),set())
        b.issuer(("twse","1103"),bars([100]*125),set())
        x=row(b)["windows"]["1"]["raw"]
        self.assertEqual((x["eligible"],x["advance"],x["decline"],x["unchanged"]),(3,1,1,1))
        self.assertAlmostEqual(x["percent_advance"],100/3,places=5)
    def test_ma_and_new_close_extrema(self):
        b=v.Breadth(CAL);b.issuer(A,bars(range(1,126)),set());b.issuer(B,bars(range(125,0,-1)),set())
        for w in (20,60,120):
            x=row(b)["windows"][str(w)]["raw"]
            self.assertEqual((x["above_ma"],x["below_ma"],x["new_close_high"],x["new_close_low"]),(1,1,1,1))
    def test_flat_not_new_high(self):
        b=v.Breadth(CAL);b.issuer(A,bars([100]*125),set())
        x=row(b)["windows"]["120"]["raw"]
        self.assertEqual((x["at_ma"],x["new_close_high"],x["new_close_low"]),(1,0,0))
    def test_warmup(self):
        b=v.Breadth(CAL);b.issuer(A,bars(range(1,126)),set())
        self.assertIsNone(row(b,j=19)["windows"]["20"]["raw"]["percent_above_ma"])
        self.assertEqual(row(b,j=20)["windows"]["20"]["raw"]["eligible"],1)
    def test_gap_resets(self):
        b=v.Breadth(CAL);b.issuer(A,bars(range(1,126),missing=(104,)),set())
        x=row(b)
        self.assertEqual(x["observed_bars"],1)
        self.assertEqual(x["windows"]["20"]["raw"]["eligible"],0)
        self.assertEqual(x["windows"]["1"]["raw"]["eligible"],1)
    def test_action_boundary(self):
        b=v.Breadth(CAL);b.issuer(A,bars(range(1,126)),{CAL[104]});b.issuer(B,bars(range(1,126)),{CAL[103]})
        x=row(b)["windows"]["20"]
        self.assertEqual(x["raw"]["eligible"],2)
        self.assertEqual(x["no_observed_action"]["eligible"],1)
        self.assertEqual(row(b)["windows"]["1"]["no_observed_action"]["eligible"],2)
    def test_future_action_not_used(self):
        b=v.Breadth(CAL);b.issuer(A,bars(range(1,126)),{CAL[124]})
        self.assertEqual(row(b,j=123)["windows"]["20"]["no_observed_action"]["eligible"],1)
        self.assertEqual(row(b)["windows"]["20"]["no_observed_action"]["eligible"],0)
    def test_market_separation_and_conservation(self):
        b=v.Breadth(CAL);b.issuer(A,bars(range(1,126)),set());b.issuer(C,bars(range(125,0,-1)),set())
        self.assertEqual(len(b.result()),250)
        self.assertEqual(sum(x["observed_bars"] for x in b.result()),250)
        self.assertEqual(row(b,"tpex")["windows"]["1"]["raw"]["decline"],1)
    def test_duplicate_bad_bar_and_dates(self):
        b=v.Breadth(CAL);b.issuer(A,{},set())
        with self.assertRaisesRegex(ValueError,"ISSUER"):b.issuer(A,{},set())
        with self.assertRaisesRegex(ValueError,"BAR_DATE"):b.issuer(B,{"1900-01-01":(1,1,1,1,0)},set())
        with self.assertRaisesRegex(ValueError,"OHLCV"):v.Breadth(CAL).issuer(A,{CAL[0]:(2,1,1,2,0)},set())
    def test_calendar(self):
        with self.assertRaisesRegex(ValueError,"CALENDAR"):v.Breadth([CAL[1],CAL[0]])
        with self.assertRaisesRegex(ValueError,"CALENDAR"):v.Breadth([CAL[0],CAL[0]])

if __name__=="__main__":unittest.main()
