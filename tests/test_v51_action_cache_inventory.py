import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from scripts.v51_action_cache_inventory import audit,SCOPE
from scripts.twse_official_research_action_reconcile import EXACT_SOURCES

def preview():
    e={"market":"twse","stock_id":"2330","ex_date":"2025-01-03",
       "action_type_candidate":"CASH_DIVIDEND","official_source":next(iter(EXACT_SOURCES[("twse","ex")])),
       "source_raw_record_sha256":"a"*64,"issuer_original_announcement_time_verified":False,
       "historical_total_return_adjustment_verified":False,"reference_price_factor_if_available":0.99,
       "explicit_cash_dividend_per_share":1,"share_exchange_per_thousand_if_available":None}
    sources=[]
    for (m,k),urls in EXACT_SOURCES.items():
        n=int((m,k)==("twse","ex"))
        sources.append({"market":m,"kind":k,"source":sorted(urls)[0],"received_rows":n,
            "four_digit_candidates":n,"excluded_outside_requested_date_range":0,
            "excluded_non_common_stock_or_unknown":0})
    return {"schema_version":1,"scope":SCOPE,"query_from":"2025-01-01","query_to":"2025-01-31",
        "first_seen_at_utc":"2025-02-01T00:00:00+00:00","verified_total_return_labels":False,
        "raw_price_labels_still_unadjusted":True,"no_historical_issuer_publication_vintages_in_feed":True,
        "not_full_five_year_issuer_or_dividend_coverage":True,"production_corporate_actions_modified":False,
        "database_writes":0,"LINE_or_trading_enabled":False,"paid_data_used":False,
        "source_evidence":sources,"raw_four_digit_source_events":1,"distinct_candidate_economic_events":1,
        "duplicate_economic_feed_records":0,"candidates":[e]}

class Inventory(unittest.TestCase):
    def test_exact_preview_dedup_and_unknown_schema(self):
        with TemporaryDirectory() as root:
            folder=Path(root)/"official-action-cache"
            folder.mkdir()
            for name,obj in (("a",preview()),("b",preview()),("c",{"raw_base64":"AA==","data":[]})):
                (folder/(name+".json")).write_text(json.dumps(obj))
            r=audit(root)
            self.assertEqual(r["files_seen"],3)
            self.assertEqual(r["candidate_economic_events"],1)
            self.assertEqual(r["calendar_days_in_structural_preview_periods"],31)
            self.assertEqual(r["folders"]["official-action-cache"]["other_schema_not_admitted"],1)
            self.assertFalse(r["corporate_action_coverage_verified"])
            self.assertEqual(r["approved_training_rows"],0)
    def test_bad_preview_never_admitted(self):
        with TemporaryDirectory() as root:
            obj=preview()
            obj["source_evidence"][0]["received_rows"]=99
            (Path(root)/"action-bad.json").write_text(json.dumps(obj))
            r=audit(root)
            self.assertEqual(r["candidate_economic_events"],0)
            self.assertEqual(r["folders"]["root"]["blocked_file_or_preview"],1)
    def test_empty_scope_remains_blocked(self):
        with TemporaryDirectory() as root:
            r=audit(root)
            self.assertEqual(r["files_seen"],0)
            self.assertEqual(r["model_release"],"BLOCKED")
