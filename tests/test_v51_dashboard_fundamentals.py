import unittest
from datetime import date,datetime,timezone
from decimal import Decimal as D
from scripts.v51_dashboard_fundamentals import assemble,attach,render_fundamentals,sql

class DashboardFundamentals(unittest.TestCase):
    def fixture(self):
        details={"2330":{"market":"twse"},"6488":{"market":"tpex"}}
        base={"market":"twse","stock_id":"2330","period_end":date(2026,9,30),
              "first_observed_at":datetime(2026,11,21,tzinfo=timezone.utc),"payload_sha256":"a"*64}
        rows={"income":[{**base,"basic_eps_ytd_ntd":D("8"),"eps_outlier_suppressed":False,"net_income_ytd_thousands_ntd":D(100)}],
              "balance":[{**base,"assets_thousands_ntd":D(1000),"liabilities_thousands_ntd":D(400),"equity_thousands_ntd":D(600),
                          "current_assets_thousands_ntd":D(300),"current_liabilities_thousands_ntd":D(100),"accounting_identity_verified":True}],
              "revenue":[{**base,"period_end":date(2026,10,31),"reported_revenue_thousands_ntd":D(200),"reported_yoy_pct":D("12.5")}]}
        return details,rows

    def test_coverage_ratios_and_no_fake_valuation(self):
        d,r=self.fixture()
        observed=assemble(d,"2026-12-01",r)
        self.assertEqual(observed["2330"]["balance"]["debt_ratio"],D(40))
        self.assertEqual(observed["2330"]["balance"]["current_ratio"],D(3))
        self.assertEqual(observed["2330"]["income"]["eps_ytd"],D(8))
        self.assertEqual(observed["6488"],{})
        data={"stock_details":d}
        attach(data,observed)
        self.assertEqual(data["fundamental_coverage"]["all_three"],1)
        page=render_fundamentals(d["2330"]["fundamentals"])
        self.assertIn("年初累計 EPS",page)
        self.assertIn("本益比、股價淨值比",page)
        self.assertIn("不提供估算值",page)

    def test_late_revision_and_ambiguous_tie_reject(self):
        d,r=self.fixture()
        r["income"][0]["first_observed_at"]=datetime(2026,12,1,5,31,tzinfo=timezone.utc)
        with self.assertRaisesRegex(ValueError,"FUNDAMENTAL_PROVENANCE"):
            assemble(d,"2026-12-01",r)
        d,r=self.fixture()
        r["income"].append(dict(r["income"][0]))
        with self.assertRaisesRegex(ValueError,"FUNDAMENTAL_PROVENANCE"):
            assemble(d,"2026-12-01",r)

    def test_missing_ratio_and_suppressed_eps(self):
        d,r=self.fixture()
        r["balance"][0]["current_liabilities_thousands_ntd"]=D(0)
        r["income"][0]["eps_outlier_suppressed"]=True
        a=assemble(d,"2026-12-01",r)["2330"]
        self.assertIsNone(a["balance"]["current_ratio"])
        self.assertIsNone(a["income"]["eps_ytd"])

    def test_query_scope(self):
        for k in ("income","balance","revenue"):
            q=sql(k)
            self.assertIn("first_observed_at<=%s",q)
            self.assertIn("stock_id=ANY(%s::text[])",q)
            self.assertIn("dense_rank()",q)
            self.assertNotIn("UPDATE ",q.upper())
