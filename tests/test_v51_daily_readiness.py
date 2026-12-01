import unittest
import tempfile
from pathlib import Path
from scripts.v51_daily_readiness import health
from scripts import v51_offline_launch as launch
from tests.test_v51_offline_launch import OfflineLaunch

class DailyReadiness(unittest.TestCase):
    def fixture(self):
        return {"signal_date":"2026-12-01","chip_reference_date":"2026-11-30",
                "research_only":True,"trade_authorized":False,"model_release":"BLOCKED",
                "prospective_holdout_started":False,"partial_bundle":True,
                "counts":{"technical_rows":20,"joined_rows":10,"score_rows":20,"next_chip_rows":None},
                "joined_by_market":{"twse":5,"tpex":5},"stock_details":{str(i):{} for i in range(10)}}

    def test_partial_never_authorizes_next(self):
        r=health(self.fixture())
        self.assertFalse(r["completion_marker_authenticated"])
        self.assertFalse(r["prior_state_available_for_next_session"])
        self.assertFalse(r["next_session_retrieval_authorized"])
        self.assertIsNone(r["next_chip_rows"])
        self.assertEqual(r["http_request_attempts"],0)
        self.assertNotIn("stock_details",r)

    def test_complete_parent_not_calendar_authority(self):
        d=self.fixture()
        d["partial_bundle"]=False
        d["counts"]["next_chip_rows"]=11
        r=health(d)
        self.assertTrue(r["prior_state_available_for_next_session"])
        self.assertFalse(r["next_session_retrieval_authorized"])
        self.assertFalse(r["settlement_maturity_assessed"])

    def test_invalid_counts_and_coverage(self):
        d=self.fixture()
        d["counts"]["score_rows"]=19
        with self.assertRaisesRegex(ValueError,"READINESS_COUNTS"):
            health(d)
        d=self.fixture()
        d["fundamental_coverage"]={"cohort":9,"database_writes":0}
        with self.assertRaisesRegex(ValueError,"READINESS_COVERAGE"):
            health(d)

    def test_check_only_launcher(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)
            vault=OfflineLaunch().fixture(root)
            (root/"v51-valuation-probe-20261201.json").touch()
            args=launch.arguments(root,vault,check_only=True)
            self.assertIn("--health-only",args)
            self.assertIn("--with-valuation",args)
            self.assertIn("--use-fundamentals-cache",args)
            self.assertNotIn("--enable-holdings-ledger",args)
            self.assertNotIn("--with-fundamentals",args)
