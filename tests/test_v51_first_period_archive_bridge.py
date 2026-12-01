import ast
from types import SimpleNamespace
import numpy as np
from pathlib import Path
import unittest
from scripts.v51_first_period_archive_audit import index,verify_chronology,source_url,verify_ranking,official_day
from scripts.v51_mops_feature_bridge_audit import compare_technical,FEATURE_NAMES,LatestEligible,cutoff_diagnostics

class ArchiveBridgeTests(unittest.TestCase):
    def test_duplicate_and_excluded(self):
        r={"market":"twse","stock_id":"2330"}
        with self.assertRaisesRegex(ValueError,"DUPLICATE"):
            index([r,r])
        with self.assertRaisesRegex(ValueError,"IDENTITY"):
            index([dict(r,stock_id="1589")])
    def test_chronology(self):
        t="2026-11-30T15:30:11+08:00"
        verify_chronology(t,"2026-11-30T15:32:30+08:00")
        for end in ("2026-11-30T15:30:00+08:00","2026-12-01T09:00:00+08:00"):
            with self.assertRaises(ValueError):
                verify_chronology(t,end)
        with self.assertRaises(ValueError):
            verify_chronology(t,"2026-11-30T15:32:30")
    def test_official_url_and_date(self):
        u="https://www.twse.com.tw/rwd/zh/afterTrading/MI_INDEX?date=20261130&type=ALLBUT0999&response=json"
        source_url("twse",u)
        for v in (u.replace("20261130","20261201"),u.replace("https:","http:"),u.replace("www.twse.com.tw","example.org")):
            with self.assertRaises(ValueError):
                source_url("twse",v)
        self.assertEqual(official_day({"date":"115/11/30"}),"2026-11-30")
    def test_rank_and_portfolio(self):
        rows=[{"market":m,"stock_id":str(2000+i),"score":float(20-i),"rank":i+1} for m in ("twse","tpex") for i in range(20)]
        ports=[{"market":m,"eligible_stocks":20,"weight_per_position":.05,"top20":[r for r in rows if r["market"]==m]} for m in ("twse","tpex")]
        verify_ranking(rows,ports)
        ports[0]["top20"]=list(reversed(ports[0]["top20"]))
        with self.assertRaisesRegex(ValueError,"PORTFOLIO"):
            verify_ranking(rows,ports)
    def test_compare_technical(self):
        old=[{"market":"twse","stock_id":"2330","technical_smc_features":dict.fromkeys(FEATURE_NAMES,0.0)}]
        row=("twse","2330",[1.0]+[0.0]*14)
        result=compare_technical([row],old)
        self.assertEqual(result["any_technical_difference"],1)
        self.assertEqual(result["mismatches_by_factor"],{"raw_ret5":1})
    def test_compare_no_common(self):
        with self.assertRaisesRegex(ValueError,"NO_COMMON"):
            compare_technical([],[])
    def test_legacy_schema_literal_without_import(self):
        source=Path(__file__).resolve().parents[1]/"src"/"raw_factor_feature_bridge.py"
        tree=ast.parse(source.read_text(encoding="utf-8-sig"))
        values=[ast.literal_eval(node.value) for node in tree.body
                if isinstance(node,ast.Assign)
                and any(isinstance(t,ast.Name) and t.id=="FEATURE_NAMES" for t in node.targets)]
        self.assertEqual(values,[FEATURE_NAMES])
        self.assertEqual(len(set(FEATURE_NAMES)),12)
    def test_latest_eligible_not_calendar_end(self):
        q=LatestEligible()
        for i in range(10):
            q.add(3,i)
            q.add(1,i)
            if i<4:
                q.add(4,i)
        self.assertEqual(q.selected({1:None,3:None}),(3,list(range(10))))
        self.assertEqual(q.rows[4],list(range(4)))
        with self.assertRaisesRegex(ValueError,"LATEST_ELIGIBLE_DRIFT"):
            q.selected({4:None})
    def test_latest_advances_only_at_minimum(self):
        q=LatestEligible()
        for i in range(10):
            q.add(1,i)
        for i in range(9):
            q.add(2,i)
        self.assertEqual(q.latest,1)
        q.add(2,9)
        self.assertEqual(q.selected({1:None,2:None}),(2,list(range(10))))
        self.assertNotIn(1,q.rows)
    def test_cutoff_missing_date_not_imputed(self):
        dates=[f"day-{i:02}" for i in range(22)]
        a=("twse","2330")
        b=("tpex","6488")
        bars={k:np.ones((22,3)) for k in (a,b)}
        chips={a:np.full((22,3),np.nan),b:np.ones((22,3))}
        join=SimpleNamespace(c=SimpleNamespace(calendar=dates,bars=bars),chips=chips)
        result=cutoff_diagnostics(join,{"twse":set(dates)-{dates[10]},"tpex":set(dates)},
                                  [(*a,[0]*12),(*b,[0]*12)])
        self.assertEqual(result["twse"]["missing_daily_institutional_dates"],[dates[10]])
        self.assertEqual(result["twse"]["technical_and_chip_intersection"],0)
        self.assertEqual(result["tpex"]["technical_and_chip_intersection"],1)
        self.assertEqual(result["twse"]["required_prior_20_sessions"],dates[1:21])
