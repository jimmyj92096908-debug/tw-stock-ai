import hashlib
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from datetime import date
import unittest
from scripts.v51_gap_cache_triage import classify
from scripts.v51_issuer_depth import summarize_depth
from tests.test_twse_archive_backtest_input_audit import row

class GapTriage(unittest.TestCase):
    def test_gap_keys_not_before_first_observation(self):
        days=["2025-01-02","2025-01-03","2025-01-06","2025-01-07","2025-01-08"]
        keys={}
        summarize_depth([("twse","2330",days[1]),("twse","2330",days[3])],
                        days,{"twse":{"2330"},"tpex":set()},keys)
        self.assertEqual(keys,{("twse",days[2]):{"2330"},("twse",days[4]):{"2330"}})
    def test_cache_candidate_block_and_absence(self):
        with TemporaryDirectory() as root:
            f=Path(root)/"official-twse-bulk-price-cache"
            f.mkdir()
            for d,bad in (("2025-01-03",False),("2025-01-06",True)):
                raw=b'{}'
                (f/f"{d}.response.json").write_bytes(raw)
                (f/f"{d}.receipt.json").write_text(json.dumps({"sha256":"0"*64 if bad else hashlib.sha256(raw).hexdigest()}))
            gaps={("twse","2025-01-03"):{"2330","2317"},("twse","2025-01-06"):{"2330"},("tpex","2025-01-03"):{"3105"}}
            r=classify(gaps,root,parser=lambda m,p,d:[row(trade_date=d)])
            self.assertEqual(r["markets"]["twse"]["counts"]["valid_candidate_in_cache"],1)
            self.assertEqual(r["markets"]["twse"]["counts"]["no_valid_candidate_in_parsed_cache"],1)
            self.assertEqual(r["markets"]["twse"]["counts"]["cache_pair_blocked"],1)
            self.assertEqual(r["markets"]["tpex"]["counts"]["no_complete_cache_pair"],1)
            self.assertEqual(r["approved_new_rows"],0)
    def test_duplicate_source_blocks_whole_cache_pair(self):
        with TemporaryDirectory() as root:
            f=Path(root)/"official-twse-bulk-price-cache"
            f.mkdir()
            d="2025-01-03"
            raw=b'{}'
            (f/f"{d}.response.json").write_bytes(raw)
            (f/f"{d}.receipt.json").write_text(json.dumps({"sha256":hashlib.sha256(raw).hexdigest()}))
            r=classify({("twse",d):{"2330"}},root,parser=lambda m,p,d:[row(trade_date=d)]*2)
            self.assertEqual(r["markets"]["twse"]["counts"]["cache_pair_blocked"],1)
            self.assertEqual(r["markets"]["twse"]["counts"]["valid_candidate_in_cache"],0)

    def test_empty_market_emits_all_zero_counters(self):
        with TemporaryDirectory() as root:
            r=classify({},root)
            for m in ("twse","tpex"):
                self.assertEqual(r["markets"][m]["counts"],
                    {"gap_keys":0,"no_complete_cache_pair":0,"valid_candidate_in_cache":0,
                     "no_valid_candidate_in_parsed_cache":0,"cache_pair_blocked":0,"cache_pairs_parsed":0})
