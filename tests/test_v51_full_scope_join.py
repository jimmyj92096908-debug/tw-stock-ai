import unittest
from scripts.v51_full_scope_technical import bounded_full,join_features,coverage_gate,FULL_MAX_BYTES
from scripts.v51_action_history_pilot import MAX_BYTES

class FullScopeJoin(unittest.TestCase):
    def test_scoped_response_limit(self):
        self.assertGreater(FULL_MAX_BYTES,MAX_BYTES)
        self.assertEqual(bounded_full([b"ab",b"cd"],4),b"abcd")
        with self.assertRaisesRegex(ValueError,"FULL_RESPONSE_LIMIT"):
            bounded_full([b"ab",b"cde"],4)
        with self.assertRaisesRegex(ValueError,"FULL_EMPTY_RESPONSE"):
            bounded_full([])
    def test_join_by_identity_not_position(self):
        t=[["twse","2330","2026-11-30",[1.]*12],["tpex","6488","2026-11-30",[2.]*12]]
        c=[["tpex","6488",[3.]*3],["twse","2317",[4.]*3]]
        self.assertEqual(join_features(t,c),[("tpex","6488",[2.]*12+[3.]*3)])
    def test_reject_bad_identity_and_features(self):
        a=["twse","2330","2026-11-30",[1.]*12]
        for t in ([a,a],[["twse","1589","2026-11-30",[1.]*12]],
                  [["twse","2330","2026-11-27",[1.]*12]],
                  [["twse","2330","2026-11-30",[float("nan")]*12]]):
            with self.assertRaises(ValueError):
                join_features(t,[])
    def test_per_market_coverage(self):
        chip=[(m,str(1000+i),[0]*3) for m in ("twse","tpex") for i in range(10)]
        self.assertFalse(coverage_gate([r for r in chip if r[0]=="twse"],chip))
        self.assertTrue(coverage_gate([r for r in chip if r[1]!="1000"],chip))
        self.assertFalse(coverage_gate([r for r in chip if r[1] not in ("1000","1001")],chip))
