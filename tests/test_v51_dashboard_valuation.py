import json
import unittest
from decimal import Decimal
from scripts import v51_dashboard_valuation as v

class DashboardValuation(unittest.TestCase):
    def raw(self,m,rows):
        t={"fields":v.FIELDS[m],"data":rows}
        if m=="twse":
            obj={**t,"date":"20261201","stat":"OK","total":len(rows),"title":"115年12月01日 個股日本益比、殖利率及股價淨值比"}
        else:
            obj={"date":"20261201","stat":"ok","tables":[{**t,"date":"115/12/01"}]}
        return json.dumps(obj).encode()

    def test_missing_and_valid_numbers(self):
        r=v.parse("twse",self.raw("twse",[["2330","台積電","1,000.00","0","114","20","5","115/3"]]),1)["2330"]
        self.assertEqual(r["close"],Decimal(1000))
        self.assertEqual(r["yield_pct"],Decimal(0))
        self.assertEqual(r["pe"],Decimal(20))
        self.assertIsNone(v.number("-2",positive=True))
        self.assertIsNone(v.number("1,00"))
        self.assertIsNone(v.number("NaN"))
        self.assertIsNone(v.number("--"))

    def test_cohort_price_and_name_gate(self):
        t=v.parse("twse",self.raw("twse",[["2330","台積電","1000","0","114","20","5","115/3"],["2317","鴻海","100","2","114","10","1","115/3"]]),2)
        p=v.parse("tpex",self.raw("tpex",[["6488","環球晶","--","2","114","3","1.5","115/3"]]),1)
        d={"stock_details":{"2330":{"market":"twse","raw_close":1000.0,"quote_name":"台積電"},"2317":{"market":"twse","raw_close":99.0,"quote_name":"鴻海"},"6488":{"market":"tpex","raw_close":300.0,"quote_name":"環球晶"}}}
        v.attach(d,{"twse":t,"tpex":p})
        self.assertEqual(d["valuation_coverage"]["matched"],2)
        self.assertEqual(d["valuation_coverage"]["close_mismatch"],1)
        self.assertEqual(d["valuation_coverage"]["all_three"],1)
        self.assertEqual(d["stock_details"]["2330"]["valuation"]["earnings_yield_pct"],Decimal(5))
        self.assertIsNone(d["stock_details"]["6488"]["valuation"]["pe"])
        self.assertIn("未做估值報表價格交叉核對",v.render_valuation(d["stock_details"]["6488"]["valuation"],"2026-12-01"))

    def test_duplicate_schema_and_date(self):
        row=["2330","台積電","1000","0","114","20","5","115/3"]
        with self.assertRaisesRegex(ValueError,"VALUATION_DUPLICATE"):
            v.parse("twse",self.raw("twse",[row,row]),2)
        raw=self.raw("twse",[row]).replace(b"20261201",b"20261130")
        with self.assertRaisesRegex(ValueError,"VALUATION_DATE"):
            v.parse("twse",raw,1)

    def test_excluded_and_name_mismatch(self):
        p=v.parse("tpex",self.raw("tpex",[["1589","排除","10","2","114","3","1.5","115/3"],["6488","甲","10","2","114","3","1.5","115/3"]]),2)
        self.assertNotIn("1589",p)
        d={"stock_details":{"6488":{"market":"tpex","raw_close":100.,"quote_name":"乙"}}}
        v.attach(d,{"twse":{},"tpex":p})
        self.assertEqual(d["valuation_coverage"]["name_mismatch"],1)
        self.assertIsNone(d["stock_details"]["6488"]["valuation"])
