import copy
import math
import unittest
from scripts import v115d_research_performance as d
from scripts import v113h8_daily_bundle as b

def fixture():
    books=[]
    for i,n in enumerate(d.a.COUNTS):
        day=d.a.DATES[i//2]
        m=("twse","tpex")[i%2]
        entry=d.a.DATES[i//2+1] if i//2<4 else None
        count=math.ceil(n*.2)
        for h in (5,20):
            rows=[{"stock_id":str(2000+j),"rank":j+1,"budget_cents":100_000_000//count,
                "hypothetical_quantity":0 if entry else None,
                "hypothetical_cost_cents":0 if entry else None,
                "entry_candidate_status":"ZERO_SHARE_BUDGET" if entry else "ENTRY_SESSION_NOT_OBSERVED",
                "core_status":"PENDING_ENDPOINT","marks":[{"date":entry,"market_value_cents":0}] if entry else [],
                "actual_fill_verified":False,"settled":False,"realized_pnl_cents":None} for j in range(count)]
            books.append({"market":m,"signal_date":day,"horizon":h,"primary_stride_arm":i<2,
                "entry_date_candidate":entry,"endpoint_date_candidate":None,"path_count":count,
                "initial_cents":100_000_000,"bps":25,"candidate_cash_cents":100_000_000 if entry else None,
                "quote_nav_curve":[{"date":entry,"hypothetical_cash_cents":100_000_000,"quote_nav_cents":100_000_000}] if entry else [],
                "rows":rows,"rows_sha256":b.g.digest(rows),"settled":False,"net_return":None,"actual_fills":0})
    return {"status":"V113G1_HISTORICAL_LEDGER_PREFLIGHT_COMPLETE","historical_replay_only":True,
        "overlapping_windows_not_aggregated":True,"real_cash_ledger_verified":False,"profitability_verified":False,
        "trade_authorized":False,"actual_fills":0,"settled_paths":0,"model_release":"BLOCKED",
        "windows":books,"windows_sha256":b.g.digest(books)}

class Performance(unittest.TestCase):
    def test_counts_and_unknown_vs_zero(self):
        r=d.project(fixture(),b)
        self.assertEqual((r["research_windows"],r["selected_paths"],r["pending_entry_paths"]),(20,2856,566))
        self.assertEqual(r["complete_windows"],0)
        self.assertIsNone(r["portfolio_return"])
        self.assertIsNone(r["aggregate_sharpe"])
        self.assertIsNone(r["windows"][0]["hypothetical_win_rate"])
        self.assertIsNone(r["windows"][0]["hypothetical_max_drawdown"])
        self.assertEqual(r["windows"][0]["positions"][0]["hypothetical_quantity"],0)
        self.assertIsNone(r["windows"][-1]["positions"][0]["hypothetical_quantity"])

    def test_digest_and_real_fill_blocked(self):
        r=fixture()
        r["windows"][0]["rows"][0]["hypothetical_quantity"]=10
        with self.assertRaisesRegex(ValueError,"LEDGER_DIGEST"):d.project(r,b)
        r=fixture();r["actual_fills"]=1
        with self.assertRaisesRegex(ValueError,"LEDGER_SCOPE"):d.project(r,b)

    def test_independent_capital_and_no_pooling(self):
        r=fixture()
        r["overlapping_windows_not_aggregated"]=False
        with self.assertRaisesRegex(ValueError,"LEDGER_SCOPE"):d.project(r,b)
        r=fixture()
        r["windows"][0]["initial_cents"]=999999
        r["windows_sha256"]=b.g.digest(r["windows"])
        with self.assertRaisesRegex(ValueError,"BASELINE_ONLY"):d.project(r,b)

    def test_asset(self):
        html=d.ASSET.read_text(encoding="utf-8")
        self.assertIn("initPerformance()",html)
        self.assertIn("窗口有重疊，不合併成總資產",html)
        self.assertIn("尚未完成",html)
        self.assertNotIn("innerHTML",html)
        self.assertNotIn("https://",html)

if __name__=="__main__":unittest.main()
