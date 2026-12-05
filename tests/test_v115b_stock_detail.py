import unittest
from unittest.mock import Mock
from scripts import v115b_stock_detail as b
from tests.test_v115a_local_research_app import fixture

def bar(m="twse",s="2000"):
    return {"market":m,"stock_id":s,"open":10,"high":11,"low":9,"close":10.5,"volume":1000}

def scaled(z):
    return tuple(int(z[k]*10000) for k in ("open","high","low","close"))

def source():
    return {"affected":set(),"prices":{("twse","quote"):{("twse","2000"):bar()},
        ("tpex","full"):{("tpex","2000"):bar("tpex")},
        ("tpex","regular"):{("tpex","2000"):bar("tpex")}}}

class Detail(unittest.TestCase):
    def test_raw_quote_units_and_vintage(self):
        r=b.quote("twse","2000",b.a.DATES[0],source(),Mock(),scaled)
        self.assertEqual((r["open"],r["high"],r["low"],r["close"],r["volume_shares"]),(10,11,9,10.5,1000))
        self.assertTrue(r["volume_vintage_review"])
        self.assertFalse(b.quote("twse","2000",b.a.DATES[-1],source(),Mock(),scaled)["volume_vintage_review"])

    def test_missing_and_action_never_imputed(self):
        s=source();s["affected"].add(("twse","2000"))
        self.assertIsNone(b.quote("twse","2000",b.a.DATES[0],s,Mock(),scaled))
        self.assertIsNone(b.quote("twse","9999",b.a.DATES[0],s,Mock(),scaled))

    def test_tpex_requires_source_parity(self):
        f=Mock(return_value=None)
        self.assertIsNone(b.quote("tpex","2000",b.a.DATES[0],source(),f,scaled))
        f.assert_called_once()
        f.return_value=bar("tpex")
        self.assertEqual(b.quote("tpex","2000",b.a.DATES[0],source(),f,scaled)["close"],10.5)

    def test_exact_roster_and_no_future_bars(self):
        snap=b.a.project(fixture())
        groups=[{"market":g["market"],"date":g["date"],"chip_source_date":"fixture",
            "rows":[{"stock_id":r["stock_id"],"features":[0.1]*15} for r in g["scores"]["5"]]} for g in snap["groups"]]
        names=[f"factor{i}" for i in range(15)]
        sources={d:source() for d in b.a.DATES}
        r=b.extend(snap,groups,names,sources,lambda x,y:x if x and y else None,scaled)
        self.assertEqual(r["detail_rows"],7123)
        self.assertEqual(r["source_receipts_replayed"],45)
        self.assertEqual(r["groups"][0]["details"]["2000"]["bar_dates"],[b.a.DATES[0]])
        self.assertEqual(len(r["groups"][-1]["details"]["2000"]["bars"]),5)
        self.assertIsNone(r["groups"][0]["details"]["2001"]["bars"][0])
        self.assertFalse(r["trade_authorized"])
        groups[0]["rows"][0]["stock_id"]="9999"
        with self.assertRaisesRegex(ValueError,"FEATURE_ROSTER"):
            b.extend(snap,groups,names,sources,lambda x,y:x,scaled)

    def test_asset(self):
        html=b.ASSET.read_text(encoding="utf-8")
        self.assertIn("stockDetail(g.details[sid],d)",html)
        self.assertIn("原始 K 線",html)
        self.assertIn("15 項模型因子",html)
        self.assertNotIn("innerHTML",html)
        self.assertNotIn("https://",html)

if __name__=="__main__":unittest.main()
