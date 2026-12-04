import unittest
from pathlib import Path
from unittest.mock import patch
from scripts import v110_sector_factor_archive as v
from tests.test_v110_sector_history_coverage import fixture

def manifest(cal,records):
    return [{"date":day,"status":v.b.GOOD,"sector_count":len(records[day]),"sha256":"a"*64} for day in cal]

class Archive(unittest.TestCase):
    def test_pin(self):
        self.assertRegex(v.FINAL_SHA,r"^[0-9a-f]{64}$")
        with patch.object(v.p,"read_bounded",return_value=b"{}"),self.assertRaisesRegex(ValueError,"V110E_FINAL_SHA"):
            v.gate(Path("."))

    def test_full_rows_and_lineage(self):
        cal,idx,records=fixture()
        m=manifest(cal,records)
        r=v.archive(cal,idx,records,m)
        self.assertEqual(len(r["rows"]),1620)
        self.assertEqual(r["ranked_rows"],180)
        self.assertEqual(r["ranked_dates"],15)
        self.assertEqual(r["rank_change_rows"],120)
        self.assertEqual(r["ranked_peer_count_date_counts"],{12:15})
        self.assertEqual(r["latest_rank_date"],cal[-1])
        for row in r["rows"]:
            self.assertEqual(row["source_sha256"],"a"*64)
            self.assertEqual(row["market"],"twse")
            self.assertIsNone(row["historical_available_at"])
            self.assertFalse(row["model_admitted"])
            self.assertFalse(row["historical_sector_membership_verified"])
            self.assertEqual(set(row["windows"]),{"20","60","120"})

    def test_missing_day_rejected(self):
        cal,idx,records=fixture(3)
        m=manifest(cal,records)
        del records[cal[1]]
        with self.assertRaisesRegex(ValueError,"FULL_CALENDAR"):
            v.archive(cal,idx,records,m)

    def test_manifest_order_rejected(self):
        cal,idx,records=fixture(3)
        with self.assertRaisesRegex(ValueError,"FULL_CALENDAR"):
            v.archive(cal,idx,records,manifest(cal,records)[::-1])

    def test_bad_hash_and_counts(self):
        cal,idx,records=fixture(3)
        for key,value in (("sha256","bad"),("sector_count",0),("status","SOURCE_REVIEW")):
            m=manifest(cal,records);m[0][key]=value
            with self.assertRaisesRegex(ValueError,"MANIFEST_SCHEMA"):
                v.archive(cal,idx,records,m)

    def test_no_future_factor_leakage(self):
        cal,idx,records=fixture()
        full=v.archive(cal,idx,records,manifest(cal,records))
        short=cal[:125];subset={day:records[day] for day in short}
        partial=v.archive(short,{day:idx[day] for day in short},subset,manifest(short,subset))
        self.assertEqual(full["rows"][:len(partial["rows"])],partial["rows"])

if __name__=="__main__":unittest.main()
