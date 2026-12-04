import copy
from datetime import date,timedelta
from fractions import Fraction
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from scripts import v110_tpex_sector_momentum as n

CAL=[(date(2022,1,1)+timedelta(days=i)).isoformat() for i in range(132)]

def rows(cal=CAL,extra=False,gap=False):
    out=[]
    for i,d in enumerate(cal):
        for s,step in (("A",1),("B",2),("電子工業類",9),("C",3)):
            if s=="C" and (not extra or i==0):continue
            if gap and s=="A" and i==110:continue
            for kind in n.KINDS:
                value=100+i*(step if kind=="price" else 10-step)
                out.append({"market":"tpex","date":d,"sector_label":s,"kind":kind,
                    "index_label":s+("指數" if kind=="price" else "報酬指數"),
                    "close":str(value),"base_date":"2020-01-01","source_sha256":"fixture",
                    "historical_available_at":None,"model_admitted":False})
    return out

def at(r,i,s):
    return next(z for z in r["rows"] if z["date"]==CAL[i] and z["sector_label"]==s)

class Momentum(unittest.TestCase):
    def test_exact_returns_and_warmup(self):
        r=n.features(rows(),CAL)
        self.assertIsNone(at(r,19,"A")["windows"]["20"])
        w=at(r,20,"A")["windows"]["20"]
        self.assertEqual(w["start_date"],CAL[0])
        self.assertEqual(w["price"]["return_percent"],"20.00000000")
        self.assertEqual(w["total_return"]["return_percent"],"180.00000000")
        self.assertTrue(w["price"]["above_ma"])
        self.assertIsNone(w["market_relative_return_percent"])
        self.assertIsNone(at(r,119,"A")["price_rank_score"])

    def test_rank_kind_and_aggregate(self):
        r=n.features(rows(),CAL)
        a=at(r,120,"A");b=at(r,120,"B");agg=at(r,120,"電子工業類")
        self.assertEqual(a["price_rank_score"],"0.00000000")
        self.assertEqual(a["total_return_rank_score"],"100.00000000")
        self.assertEqual(b["price_rank_score"],"100.00000000")
        self.assertEqual(a["peer_count"],2)
        self.assertIsNone(agg["price_rank_score"])
        self.assertTrue(agg["rank_excluded_aggregate"])
        self.assertEqual(at(r,125,"A")["price_rank_change_5_sessions"],"0.00000000")

    def test_ties(self):
        self.assertEqual(n.percentile({"a":Fraction(1),"b":Fraction(1),"c":Fraction(2)}),
            {"a":Fraction(25),"b":Fraction(25),"c":Fraction(100)})
        self.assertEqual(n.percentile({"a":Fraction(3),"b":Fraction(3)}),
            {"a":Fraction(50),"b":Fraction(50)})

    def test_cohort_change(self):
        r=n.features(rows(extra=True),CAL)
        self.assertEqual(at(r,120,"A")["peer_count"],2)
        self.assertIsNone(at(r,120,"C")["price_rank_score"])
        self.assertEqual(at(r,121,"A")["peer_count"],3)
        self.assertIsNone(at(r,125,"A")["price_rank_change_5_sessions"])
        self.assertIsNotNone(at(r,126,"A")["price_rank_change_5_sessions"])

    def test_gap_resets_and_no_future_leak(self):
        r=n.features(rows(gap=True),CAL)
        self.assertIsNone(at(r,130,"A")["windows"]["20"])
        self.assertIsNotNone(at(r,131,"A")["windows"]["20"])
        self.assertIsNone(at(r,131,"A")["windows"]["60"])
        a=n.features(rows(extra=True),CAL)
        b=n.features(rows(CAL[:126],extra=True),CAL[:126])
        self.assertEqual([z for z in a["rows"] if z["date"]<=CAL[125]],b["rows"])

    def test_bad_rows(self):
        raw=rows()
        for bad,err in ((raw+[raw[0]],"DUPLICATE_ROW"),(raw[1:],"PAIR_PARITY")):
            with self.assertRaisesRegex(ValueError,err):n.features(bad,CAL)
        for field,value,err in (("model_admitted",True,"ROW_SCOPE"),("close","0","VALUE_RANGE"),
                ("index_label","wrong","LABEL_PAIR"),("base_date","2030-01-01","BASE_DRIFT")):
            bad=copy.deepcopy(raw);bad[0][field]=value
            with self.assertRaisesRegex(ValueError,err):n.features(bad,CAL)

    def test_archive_hash_rejected(self):
        with TemporaryDirectory() as tmp:
            f=Path(tmp)/"values.json";f.write_bytes(b"{}")
            with self.assertRaisesRegex(ValueError,"V110M_SHA"):n.gate(f)

if __name__=="__main__":unittest.main()
