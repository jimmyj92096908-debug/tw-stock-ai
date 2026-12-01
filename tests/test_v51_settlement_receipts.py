import unittest
from pathlib import Path
from unittest.mock import patch
from scripts import v51_settlement_receipts as adapter
from tests import test_v51_research_settlement as fixture
from scripts.v51_mops_daily_score import MANIFEST,digest

class SettlementReceipts(unittest.TestCase):
    def test_chain_rejects_duplicate_and_future(self):
        base=["2026-11-27","2026-11-30"]
        a={"date":"2026-12-01","marker":"a.v51seed","source_folder":"a"}
        b={"date":"2026-12-02","marker":"b.v51seed","source_folder":"b"}
        self.assertEqual(adapter.chain_days(base,[a,b],b["date"]),[a["date"],b["date"]])
        with self.assertRaises(ValueError):
            adapter.chain_days(base,[a,b],a["date"])
        with self.assertRaisesRegex(ValueError,"SETTLEMENT_DUPLICATE_PATH"):
            adapter.chain_days(base,[a,{**b,"marker":a["marker"]}],b["date"])
        for name in ("..","../a","x/y","x\\y","C:x"):
            with self.assertRaises(ValueError):
                adapter.child(Path("."),name)

    def archive(self):
        scores,_,_=fixture.fixture()
        d="2026-12-02"
        records=[]
        for m,k,u,p in adapter.quote_jobs(signal=d):
            records.append({"market":m,"kind":k,"date":d,"captured_at_utc":"2026-12-02T07:30:00+00:00",
                            **({"status":"PARSED_DATED_QUOTE","rows":1} if k in ("quote","full","regular")
                               else {"status":"PARSED_OBSERVED_EVENTS","observed_affected_stocks":0})})
        return {"archive_type":"LOCAL_DATED_RESEARCH_SCORES_UNAPPROVED","signal_date":d,
                "chip_reference_date":"2026-12-01","manifest_sha256":MANIFEST,
                "technical_seed_records_sha256":"seed","chip_ciphertext_sha256":"chip",
                "trade_authorized":False,"prospective_holdout_started":False,"scores":scores,
                "feature_rows":[],"source_receipts":records,"local_archived_utc":"2026-12-02T07:35:00+00:00"}

    def test_archive_chain_and_score_binding(self):
        a=self.archive()
        calendar=["2026-12-01","2026-12-02"]
        p={"signal_date":calendar[-1],"manifest_sha256":MANIFEST,"research_only":True,
           "parent_seed_records_sha256":"seed","parent_chip_ciphertext_sha256":"chip",
           "parent_completion_marker_sha256":"parent","research_scores_sha256":digest(a["scores"]),
           "joined_feature_sha256":digest(a["feature_rows"]),"source_receipts_sha256":digest(a["source_receipts"])}
        marker={"signal_date":calendar[-1],"calendar_sha256":digest(calendar),"technical_proof":p,
                "counts":{"joined_rows":10,"score_rows":20}}
        adapter.validate_archive(marker,a,calendar,"seed","chip","parent")
        with self.assertRaisesRegex(ValueError,"SETTLEMENT_MARKER_CHAIN"):
            adapter.validate_archive(marker,a,calendar,"seed","chip","other")
        a["scores"][next(iter(a["scores"]))][0]["research_score"]+=1
        with self.assertRaisesRegex(ValueError,"SETTLEMENT_ARCHIVE_BINDING"):
            adapter.validate_archive(marker,a,calendar,"seed","chip","parent")

    def test_replay_uses_full_scope_and_original_cohort(self):
        a=self.archive()
        def prices(m,k,raw,*,signal):
            s="2330" if m=="twse" else "6488"
            return {(m,s):{"open":10.,"high":12.,"low":9.,"close":11.,"volume":200 if k=="full" else 100}}
        with patch.object(adapter,"replay_saved",return_value=(b"fixture",{})) as read,patch.object(adapter,"parse_price",side_effect=prices),patch.object(adapter,"parse_actions",return_value=(set(),"PARSED_OBSERVED_EVENTS")):
            rows,actions=adapter.replay_day(Path("."),a,a["signal_date"],[("tpex","6488"),("twse","2330"),("twse","2317")])
            self.assertEqual(read.call_count,7)
            self.assertEqual(rows,[["tpex","6488","2026-12-02",10.,11.,200],["twse","2330","2026-12-02",10.,11.,100]])
            self.assertEqual(actions,set())

    def test_wrong_capture_date_or_receipt_roster(self):
        a=self.archive()
        a["source_receipts"][0]["captured_at_utc"]="2026-12-01T07:30:00+00:00"
        with patch.object(adapter,"replay_saved") as read:
            with self.assertRaisesRegex(ValueError,"SETTLEMENT_RECEIPT_TIME"):
                adapter.replay_day(Path("."),a,a["signal_date"],[])
            read.assert_not_called()
        a["source_receipts"].pop()
        with self.assertRaisesRegex(ValueError,"SETTLEMENT_RECEIPT_ROSTER"):
            adapter.replay_day(Path("."),a,a["signal_date"],[])
