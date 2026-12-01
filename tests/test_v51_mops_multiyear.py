import unittest
from scripts.v51_mops_multiyear import inspect_year, merge_reports, MISSING
from scripts.v51_mops_observed_cash import review
from tests.test_v51_mops_observed_cash import row,raw

KEYS={("3416","2023-06-30")}
def result(*r):
    return review(raw(*r),target_keys=KEYS)

class MultiYear(unittest.TestCase):
    def test_announcement_not_ex_year(self):
        r=row()
        r[10]="2024/06/30"
        self.assertEqual(inspect_year(raw(r),2023,"cp950")["reported_announcement_year_counts"],{"2023":1})
        with self.assertRaises(ValueError):
            inspect_year(raw(r),2024,"cp950")
    def test_absence_does_not_remove_candidate(self):
        a,u=merge_reports(KEYS,[(2023,result(row())),(2024,result())])
        self.assertEqual(len(a),1)
        self.assertFalse(u)
    def test_identical_cross_file_not_independent(self):
        a,u=merge_reports(KEYS,[(2023,result(row())),(2024,result(row()))])
        self.assertEqual(len(a),1)
        self.assertEqual(len(a[0]["source_witnesses"]),2)
        self.assertFalse(a[0]["independent_confirmation"])
    def test_conflicting_amount(self):
        a,u=merge_reports(KEYS,[(2023,result(row())),(2024,result(row(cash="5")))])
        self.assertFalse(a)
        self.assertEqual(len(u),1)
    def test_duplicate_or_invalid_blocks_other_candidate(self):
        for r in (result(row(),row()),result(row(cash=""))):
            a,u=merge_reports(KEYS,[(2023,result(row())),(2024,r)])
            self.assertFalse(a)
            self.assertEqual(len(u),1)
    def test_missing_partition_fails(self):
        r=result()
        r["unresolved"]=[]
        with self.assertRaises(ValueError):
            merge_reports(KEYS,[(2023,r)])
