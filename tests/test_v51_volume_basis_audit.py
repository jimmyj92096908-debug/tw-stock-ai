import unittest
from scripts.v51_volume_basis_audit import hypotheses,compare,summarize,stability

class VolumeBasis(unittest.TestCase):
    def test_rounding_hypotheses(self):
        self.assertIn("floor_thousand",hypotheses(12,12499))
        self.assertIn("half_up_thousand",hypotheses(12,12499))
        self.assertNotIn("half_up_thousand",hypotheses(12,12500))
        self.assertIn("ceil_thousand",hypotheses(13,12001))
        self.assertIn("inverse_exact_thousand",hypotheses(12000,12))
        self.assertIn("exact_shares",hypotheses(1234,1234))
    def test_ohlc_guard(self):
        b={"open":10,"high":12,"low":9,"close":11,"volume":12999}
        self.assertEqual(compare("100000,120000,90000,100000,12",b),("OHLC_MISMATCH",set()))
        self.assertIn("floor_thousand",compare("100000,120000,90000,110000,12",b)[1])
        self.assertEqual(compare("100000,120000,90000,110000,12",None),("MISSING_QUOTE",set()))
    def test_nonpositive(self):
        for x,y in ((0,1000),(1,0),(True,1000)):
            with self.assertRaises(ValueError):
                hypotheses(x,y)
    def test_overlapping_counts_and_stability(self):
        a={"a":("OHLC_MATCH",hypotheses(12,12499)),"b":("OHLC_MATCH",hypotheses(12,12500))}
        b={"a":("OHLC_MATCH",hypotheses(13,13001)),"b":("OHLC_MISMATCH",set())}
        r=summarize(a)
        self.assertEqual(r["volume_hypothesis_counts"]["floor_thousand"],2)
        self.assertEqual(r["volume_hypothesis_counts"]["half_up_thousand"],1)
        self.assertEqual(stability(a,b)["both_date_hypothesis_counts"]["floor_thousand"],1)
        self.assertEqual(stability(a,b)["both_ohlc_match"],1)
