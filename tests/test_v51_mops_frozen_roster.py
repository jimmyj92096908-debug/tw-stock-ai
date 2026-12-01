import hashlib
import unittest
from unittest.mock import patch
from scripts import v51_mops_frozen_roster as m
from scripts.v51_mops_observed_cash import review
from scripts.v51_research_snapshot import enc
from tests.test_v51_mops_observed_cash import row, raw

def target(sid="3416",day="2023-06-30"):
    return {"stock_id":sid,"ex_date":day,"gap":"missing_explicit_positive_cash","affected_5d_paths":4,"affected_20d_paths":19}

class FullRoster(unittest.TestCase):
    def test_nonpriority_event_does_not_inherit_stock_amount(self):
        r=row("3045",day="2023/06/29",cash="4.3")
        x=review(raw(r),target_keys={("3045","2023-06-29")})
        self.assertEqual(x["candidate_count"],1)
        self.assertIsNone(x["candidates"][0]["exact_exchange_match"])
        self.assertIsNone(x["prior_target_sha256"])
    def test_excluded_target_fails(self):
        with self.assertRaises(ValueError):
            review(raw(row()),target_keys={("1589","2023-06-30")})
    def test_production_roster_pins_reject_partial(self):
        with self.assertRaisesRegex(ValueError,"FULL_TARGET_COUNT"):
            m.validate_roster([target()])
    def test_synthetic_join_conservation(self):
        rows=[target()]
        data=raw(row())
        with patch.multiple(m,TOTAL=1,PATHS=(4,19),TARGETS={("3416","2023-06-30")},TARGET_SHA=hashlib.sha256(enc(rows)).hexdigest(),OWNER_SHA=hashlib.sha256(data).hexdigest()):
            self.assertEqual(m.validate_roster(rows),{("3416","2023-06-30")})
            with self.assertRaisesRegex(ValueError,"OWNER_CSV_COUNT"):
                m.join_pinned(data,rows)
            changed=[dict(rows[0],affected_5d_paths=5)]
            with self.assertRaisesRegex(ValueError,"TARGET_PATH_CONSERVATION"):
                m.validate_roster(changed)
    def test_full_join_synthetic_padded_csv(self):
        rows=[target()]
        data=raw(row(), *([[""]]*984))
        with patch.multiple(m,TOTAL=1,PATHS=(4,19),TARGETS={("3416","2023-06-30")},TARGET_SHA=hashlib.sha256(enc(rows)).hexdigest(),OWNER_SHA=hashlib.sha256(data).hexdigest()):
            x=m.join_pinned(data,rows)
            self.assertEqual(x["candidate_count"],1)
            self.assertEqual(x["candidate_affected_paths"],{"5":4,"20":19})
            self.assertEqual(x["approved_training_rows"],0)
