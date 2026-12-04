import copy
from decimal import Decimal
import unittest
from scripts import v111_dual_sector_factor_catalog as a
from tests.test_v110_tpex_sector_momentum import CAL,rows

def fixture():
    cal=CAL
    tp=a.n.features(rows(),cal)["rows"]
    rel=a.o.overlay(tp,cal,{d:Decimal(100+i) for i,d in enumerate(cal)})["rows"]
    tw=[]
    for r,z in zip(tp,rel):
        w={}
        for k,x in r["windows"].items():
            y=z["windows"][k]
            w[k]=None if x is None else {"sector_return_percent":float(y["sector_price_return_percent"]),
                "market_return_percent":float(y["otc_price_return_percent"]),
                "relative_return_percent":float(y["price_relative_return_percent"]),
                "relative_direction":y["relative_direction"],"above_ma":x["price"]["above_ma"]}
        tw.append({"market":"twse","date":r["date"],"sector_label":r["sector_label"],"close":r["price_close"],
            "windows":w,"rank_excluded_aggregate":r["rank_excluded_aggregate"],
            "equal_weight_rank_score":12.5,"rank_score_change_5_sessions":-1.5,
            "source_sha256":r["source_sha256"],"historical_available_at":None,"model_admitted":False})
    return tw,tp,rel,cal

def rank_fixture(cal=CAL,change=False):
    result=[]
    for m in ("twse","tpex"):
        for i,d in enumerate(cal):
            for j in range(12):
                if change and j==11 and i==123 and m=="twse":continue
                result.append({"market":m,"date":d,"sector_label":str(j),
                    "price_close":str(100+i*(j+1 if m=="twse" else 12-j)),
                    "rank_excluded_aggregate":j==0,
                    "windows":{w:{} if i>=int(w) else None for w in a.WINDOWS}})
    return result

class Catalog(unittest.TestCase):
    def test_market_keys_and_numeric_schema(self):
        tw,tp,rel,cal=fixture()
        out=a.combine(tw,tp,rel,cal)
        self.assertEqual(len(out),len(tw)+len(tp))
        x=next(r for r in out if r["market"]=="twse" and r["date"]==cal[20] and r["sector_label"]=="A")
        y=next(r for r in out if r["market"]=="tpex" and r["date"]==cal[20] and r["sector_label"]=="A")
        self.assertEqual(x["benchmark_code"],"TAIEX")
        self.assertEqual(y["benchmark_code"],"OTC")
        self.assertEqual(Decimal(x["windows"]["20"]["price_return_percent"]),Decimal(20))
        self.assertIsNone(x["windows"]["20"]["total_return_percent"])
        self.assertEqual(Decimal(y["windows"]["20"]["total_return_percent"]),Decimal(180))
        self.assertIsNone(x["total_return_close"])
        self.assertEqual(x["native_price_rank_score"],"12.5")
        self.assertTrue(all(r["model_admitted"] is False for r in out))

    def test_keys_and_source_parity(self):
        tw,tp,rel,cal=fixture()
        with self.assertRaisesRegex(ValueError,"TPEX_KEY_PARITY"):a.combine(tw,tp,rel[:-1],cal)
        bad=copy.deepcopy(rel);bad[0]["source_sha256"]="wrong"
        with self.assertRaisesRegex(ValueError,"SOURCE_PARITY"):a.combine(tw,tp,bad,cal)
        with self.assertRaisesRegex(ValueError,"ROW_SCOPE"):a.combine(tw+[tw[0]],tp,rel,cal)

    def test_rank_convention_and_market_isolation(self):
        out=rank_fixture()
        counts,changes=a.harmonize(out,CAL)
        self.assertEqual(counts,{"twse":132,"tpex":132})
        self.assertEqual(changes,{"twse":77,"tpex":77})
        def at(m,s):return next(r for r in out if r["market"]==m and r["date"]==CAL[-1] and r["sector_label"]==s)
        self.assertEqual(at("twse","11")["common_price_rank_score"],"100.00000000")
        self.assertEqual(at("tpex","11")["common_price_rank_score"],"0.00000000")
        self.assertIsNone(at("twse","0")["common_price_rank_score"])

    def test_causal_prefix(self):
        out=rank_fixture();a.harmonize(out,CAL)
        short=CAL[:126];sub=rank_fixture(short);a.harmonize(sub,short)
        self.assertEqual([r for r in out if r["date"]<=short[-1]],sub)

    def test_gap_rejected(self):
        out=rank_fixture(change=True)
        with self.assertRaisesRegex(ValueError,"RANK_WINDOW"):a.harmonize(out,CAL)

if __name__=="__main__":unittest.main()
