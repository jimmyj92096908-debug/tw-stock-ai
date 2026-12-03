import unittest
from pathlib import Path
import tempfile
from unittest.mock import patch
from scripts import v89_credit_history_quality as v

D,E,F="2026-11-23","2026-11-24","2026-11-25"
R={"2330":"twse","8937":"tpex"}

def rows():
    result={}
    for sid,m in R.items():
        result[m,"credit"]={sid:{"market":m,"stock_id":sid,"report_date":D,
            "previous_margin":10,"current_margin":10,"previous_short":2,"current_short":2,
            "margin_arithmetic":"DIRECT_MATCH","short_arithmetic":"BOTH_MATCH_ZERO_OFFSET",
            "values":["0.1"]*5}}
        result[m,"sbl"]={sid:{"market":m,"stock_id":sid,"report_date":D,
            "previous":3000,"balance":3000,"margin_short_balance":2000,"values":["0.2"]*4}}
    return result

def jobs(days):
    return {(d,m,k) for d in days for m in v.v88.MARKETS for k in v.v88.KINDS}

class HistoryQuality(unittest.TestCase):
    def test_cross_status(self):
        for a,b,want in ((None,1,"MISSING_ENDPOINT"),(0,0,"BOTH_ZERO"),(2,2000,"SBL_1000_TIMES_CREDIT"),
                         (2,2,"OTHER_DIFFERENCE"),(0,1,"OTHER_DIFFERENCE")):
            self.assertEqual(v.cross_status(a,b),want)
    def test_healthy_coverage(self):
        a=rows()
        m,c,ar=v.daily_masks(a,R)
        self.assertEqual(len(m),0)
        self.assertEqual(c["twse"],{"SBL_1000_TIMES_CREDIT":1})
        report=v.coverage(a,m,R)
        self.assertEqual(report["all_nine_retained_by_market"],{"twse":1,"tpex":1})
        self.assertEqual(sum(report["retained_numeric"].values()),18)
    def test_bad_arithmetic_masks_only_credit_family(self):
        a=rows()
        a["twse","credit"]["2330"]["margin_arithmetic"]="UNRECONCILED"
        m,c,ar=v.daily_masks(a,R)
        self.assertEqual(set(m),{("twse","2330","credit")})
        self.assertEqual(sum(v.coverage(a,m,R)["masked_numeric"].values()),5)
    def test_cross_difference_masks_both(self):
        a=rows()
        a["tpex","sbl"]["8937"]["margin_short_balance"]=2
        m,c,ar=v.daily_masks(a,R)
        self.assertEqual(set(m),{("tpex","8937","credit"),("tpex","8937","sbl")})
        self.assertEqual(sum(v.coverage(a,m,R)["masked_numeric"].values()),9)
    def test_missing_row_not_imputed(self):
        a=rows()
        a["tpex","sbl"].clear()
        m,c,ar=v.daily_masks(a,R)
        self.assertEqual(c["tpex"],{"MISSING_ENDPOINT":1})
        result=v.coverage(a,m,R)
        self.assertEqual(sum(result["raw_numeric"].values()),14)
        self.assertEqual(sum(result["retained_numeric"].values()),14)
        self.assertEqual(result["all_nine_retained_by_market"]["tpex"],0)
    def test_transition_masks_both_endpoints(self):
        a,b=rows(),rows()
        b["twse","credit"]["2330"]["previous_margin"]=9
        ma,*_=v.daily_masks(a,R)
        mb,*_=v.daily_masks(b,R)
        c=v.compare_days(a,b,ma,mb,R)
        self.assertEqual(c["twse/current_margin"],{"DIFFERENT":1})
        self.assertEqual(c["tpex/current_margin"],{"MATCH":1})
        self.assertIn("NEXT_TRANSITION_current_margin:DIFFERENT",ma["twse","2330","credit"])
        self.assertIn("PREV_TRANSITION_current_margin:DIFFERENT",mb["twse","2330","credit"])
    def test_transition_missing_endpoint(self):
        a,b=rows(),rows()
        b["tpex","sbl"].clear()
        ma,*_=v.daily_masks(a,R)
        mb,*_=v.daily_masks(b,R)
        c=v.compare_days(a,b,ma,mb,R)
        self.assertEqual(c["tpex/balance"],{"MISSING_ENDPOINT":1})
        self.assertIn("NEXT_TRANSITION_balance:MISSING_ENDPOINT",ma["tpex","8937","sbl"])
    def test_gap_not_treated_as_adjacent(self):
        def save(d,r,s,m,c,a,p,n):
            return d,p,n
        daily,links,pilot,partial=v.audit([D,E,F],jobs([D,F]),lambda d:(rows(),{}),save,R)
        self.assertEqual(daily,[(D,False,False),(F,False,False)])
        self.assertEqual(links,{})
    def test_adjacent_endpoints(self):
        def save(d,r,s,m,c,a,p,n):
            return d,p,n
        daily,links,pilot,partial=v.audit([D,E,F],jobs([D,E,F]),lambda d:(rows(),{}),save,R)
        self.assertEqual(daily,[(D,False,True),(E,True,True),(F,True,False)])
        self.assertEqual(sum(links.values()),12)
        self.assertEqual(pilot,{"MATCH":6})
    def test_partial_day_not_admitted(self):
        a=rows()
        a.pop(("twse","credit"))
        def load(d):
            return (a,{}) if d==E else (rows(),{})
        def save(d,r,s,m,c,a,p,n):
            return d,p,n
        daily,links,pilot,partial=v.audit([D,E,F],jobs([D,F])|{(E,"tpex","credit")},load,save,R)
        self.assertEqual(partial,1)
        self.assertEqual(daily,[(D,False,False),(F,False,False)])
        self.assertEqual(links,{})
    def test_inventory_rejects_unknown(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)
            (p/"unrecognized").mkdir()
            with self.assertRaisesRegex(ValueError,"STORE_ENTRY"):
                v.inventory(p,[D],{})
    def test_encrypted_mask_readback(self):
        a=rows()
        a["twse","credit"]["2330"]["margin_arithmetic"]="UNRECONCILED"
        m,c,ar=v.daily_masks(a,R)
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)
            key=b"k"*32
            with patch.object(v.v88,"MIN_FREE",0):
                report=v.save_day(p,D,a,{},m,c,ar,False,False,R,key,0)
            raw=(p/(D+".v51seed")).read_bytes()
            self.assertNotIn(b"2330",raw)
            obj=v.open_state(raw,key)
            self.assertEqual(obj["masks"],[["twse","2330","credit",["DAILY_margin_arithmetic:UNRECONCILED"]]])
            self.assertEqual(report["bytes"],len(raw))
            self.assertEqual(sum(report["masked_numeric"].values()),5)

if __name__=="__main__":
    unittest.main()
