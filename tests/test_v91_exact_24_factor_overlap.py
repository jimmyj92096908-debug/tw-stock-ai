import unittest
from collections import Counter
import numpy as np
from scripts import v91_exact_24_factor_overlap as v

D,E,F="2026-11-23","2026-11-24","2026-11-25"
R={"2330":"twse","8937":"tpex"}
X=np.arange(15,dtype=float)
Y=np.array([.02,np.nan])

def row(m="twse",s="2330",values=None):
    return {"market":m,"stock_id":s,"values":["0.1"]*9 if values is None else values}

class ExactOverlap(unittest.TestCase):
    def test_factor_count(self):
        self.assertEqual(len(v.FIELDS),24)
        self.assertEqual(len(set(v.FIELDS)),24)
    def test_candidate_order_and_counts(self):
        a,n=v.validate_rows([row("tpex","8937"),row()],R)
        self.assertEqual(len(a),2)
        self.assertEqual(set(n.values()),{2})
    def test_missing_preserved(self):
        a,n=v.validate_rows([row(values=[None]+["0.2"]*8)],R)
        self.assertIsNone(a["twse","2330"][0])
        self.assertEqual(n[v.v90.FIELDS[0]],0)
    def test_identity_gates(self):
        for bad in ([row(),row()],[row(),row("tpex","8937")],[row("tpex","2330")],[row(s="1589")]):
            with self.assertRaisesRegex(ValueError,"V90_ROW_IDENTITY"):
                v.validate_rows(bad,R)
    def test_numeric_gates(self):
        for vals in ([None]*9,["0.1"]*8):
            with self.assertRaisesRegex(ValueError,"V90_VECTOR"):
                v.validate_rows([row(values=vals)],R)
        for vals in (["NaN"]*9,[float("inf")]*9):
            with self.assertRaisesRegex(ValueError,"V90_VALUE"):
                v.validate_rows([row(values=vals)],R)
    def test_exact_join_and_label_missing(self):
        p=v.Overlap([D,E,F],{E:{("twse","2330"):("0.1",)*9}})
        p.receive("twse","2330",E,D,X,Y)
        p.receive("twse","2330",F,E,X,Y)
        a=v.summarize(p.groups,p.candidates)
        self.assertEqual(a["totals"]["base15"],2)
        self.assertEqual(a["totals"]["joined_any"],1)
        self.assertEqual(a["totals"]["complete24"],1)
        self.assertEqual(a["totals"]["finite_raw_label_5"],1)
        self.assertEqual(a["totals"]["finite_raw_label_20"],0)
        self.assertEqual(a["complete24_signal_dates"],1)
    def test_no_cross_market_or_date_join(self):
        p=v.Overlap([D,E,F],{E:{("tpex","2330"):("0.1",)*9},
                             F:{("twse","2330"):("0.1",)*9}})
        p.receive("twse","2330",E,D,X,Y)
        a=v.summarize(p.groups,p.candidates)
        self.assertEqual(a["totals"]["joined_any"],0)
        self.assertEqual(a["totals"]["v90_without_base15"],2)
    def test_partial_candidate_not_complete(self):
        p=v.Overlap([D,E,F],{E:{("twse","2330"):(None,)+("0.1",)*8}})
        p.receive("twse","2330",E,D,X,Y)
        a=v.summarize(p.groups,p.candidates)
        self.assertEqual(a["totals"]["joined_any"],1)
        self.assertEqual(a["totals"]["complete24"],0)
        self.assertEqual(a["totals"]["numeric/"+v.v90.FIELDS[0]],0)
    def test_conservation_gate(self):
        with self.assertRaisesRegex(ValueError,"JOIN_CONSERVATION"):
            v.summarize({(E,"twse"):Counter({"base15":1,"joined_any":2})},{})
    def test_wrong_lag_baseline_rejected(self):
        p=v.Overlap([D,E,F],{})
        with self.assertRaisesRegex(ValueError,"LAG_IDENTITY"):
            p.receive("twse","2330",F,D,X,Y)

if __name__=="__main__":
    unittest.main()
