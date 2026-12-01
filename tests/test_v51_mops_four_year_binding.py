import unittest
from scripts.v51_mops_four_year_binding import amount_relation,pinned_merge,PINS

class FourYearBindingTests(unittest.TestCase):
    def test_exact_and_precision_diagnostic(self):
        self.assertEqual(amount_relation("4.30000000","4.3"),"exact")
        self.assertEqual(amount_relation("4.76385498","4.763854"),"sub_micro_ntd_difference")
        self.assertEqual(amount_relation("4.763855","4.763854"),"different")
        self.assertEqual(amount_relation("5","4.763854"),"different")
    def test_missing_not_zero(self):
        self.assertEqual(amount_relation(None,"4.3"),"mops_unresolved")
        self.assertEqual(amount_relation("4.3",None),"exchange_component_missing")
        self.assertEqual(amount_relation("4.3","0"),"exchange_component_not_positive")
    def test_nonfinite_invalid_mops(self):
        for v in ("NaN","Infinity","0","-1"):
            with self.assertRaises(ValueError):
                amount_relation(v,"1")
    def test_incomplete_files_fail_closed(self):
        with self.assertRaisesRegex(ValueError,"FOUR_YEAR_FILES_REQUIRED"):
            pinned_merge([], {})
    def test_wrong_hash_rejected_before_merge(self):
        with self.assertRaisesRegex(ValueError,"ANNUAL_RAW_HASH_DRIFT"):
            pinned_merge([], {y:b"wrong" for y in PINS})
