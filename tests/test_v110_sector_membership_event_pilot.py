import unittest
from pathlib import Path
from unittest.mock import patch
from scripts import v110_sector_membership_event_pilot as v

def fixture():
    rows={}
    for ev in v.events():
        for day,category in ((v.BEFORE,ev["old_category"]),(v.EFFECTIVE,ev["new_category"])):
            label=v.LABELS[category]
            new=category in {"綠能環保","數位雲端","運動休閒","居家生活"}
            rows[day,label]={"date":day,"sector_label":label,"market":"twse",
                "source_sha256":"a"*64,"historical_available_at":None,
                "historical_sector_membership_verified":False,"model_admitted":False,
                "contiguous_sessions":1 if new else 200,
                "windows":{"20":None,"60":None,"120":None} if new else {"20":{},"60":{},"120":{}},
                "equal_weight_rank_score":None if new else 50,
                "state":"INSUFFICIENT" if new else "MIXED"}
    return list(rows.values())

class Pilot(unittest.TestCase):
    def test_events(self):
        e={r["stock_id"]:r for r in v.events()}
        self.assertEqual(len(e),47)
        self.assertNotIn("1589",e)
        self.assertEqual(e["3708"]["old_category"],"化學工業")
        self.assertEqual(e["8462"]["old_category"],"觀光事業")
        self.assertEqual(e["6873"]["listing_note"],"INNOVATION_BOARD")
        self.assertEqual(e["6641"]["listing_note"],"FIRST_LISTING")
        self.assertEqual(e["9935"]["source_page"],3)
        self.assertEqual(e["3054"]["new_category"],"食品工業")
    def test_exact_dates_and_no_training(self):
        r=v.link(fixture())
        self.assertEqual(len(r),94)
        self.assertEqual(sum(x["rank_score"] is not None for x in r),52)
        self.assertEqual(sum(x["rank_score"] is None for x in r),42)
        self.assertTrue(all(not x["model_admitted"] and not x["stock_tradability_verified"]
            and x["historical_available_at"] is None for x in r))
        x=[z for z in r if z["stock_id"]=="8462"]
        self.assertEqual([z["sector_label_candidate"] for z in x],["觀光類指數","運動休閒類指數"])
        self.assertEqual([z["date"] for z in x],[v.BEFORE,v.EFFECTIVE])
        self.assertEqual(x[1]["windows"],{"20":None,"60":None,"120":None})
    def test_missing_factor_rejected(self):
        rows=fixture()
        with self.assertRaisesRegex(ValueError,"INDEX_ROW_MISSING"):
            v.link(rows[1:])
    def test_duplicate_rejected(self):
        rows=fixture()
        with self.assertRaisesRegex(ValueError,"FACTOR_SCOPE"):
            v.link(rows+[rows[0]])
    def test_admitted_row_rejected(self):
        rows=fixture();rows[0]["model_admitted"]=True
        with self.assertRaisesRegex(ValueError,"FACTOR_SCOPE"):
            v.link(rows)
    def test_unexpected_calendar_rejected(self):
        rows=fixture()+[{"date":"2023-07-01","sector_label":"dummy"}]
        with self.assertRaisesRegex(ValueError,"EVENT_SESSIONS"):
            v.link(rows)
    def test_archive_hash(self):
        with patch.object(v.p,"read_bounded",return_value=b"{}"),self.assertRaisesRegex(ValueError,"V110F_ARCHIVE_SHA"):
            v.gate(Path("."))
if __name__=="__main__":unittest.main()
