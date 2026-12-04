import json
import unittest
from datetime import date
from unittest.mock import patch
from scripts import v108_reduction_annual_probe as v

LO=date(2022,1,1);HI=date(2022,12,31)
A=("twse","2330","2022-02-07","CAPITAL_REDUCTION")
B=("twse","2331","2022-05-03","CAPITAL_REDUCTION")
C=("twse","2332","2023-01-03","CAPITAL_REDUCTION")

def raw(*rows):
    return json.dumps({"stat":"OK","fields":["恢復買賣日期","股票代號"],"data":list(rows)},ensure_ascii=False).encode()

class AnnualProbe(unittest.TestCase):
    def test_plan(self):
        self.assertEqual(len(v.PLAN),5)
        self.assertEqual(v.PLAN[0],(LO,HI))
        self.assertEqual(v.PLAN[-1],(date(2026,1,1),date(2026,11,27)))
    def test_known_and_new_gap(self):
        x=v.profile(raw(["111/02/07","2330"],["111/05/03","2331"]),LO,HI,{A,C},{"2022-05-03"})
        self.assertEqual(x["known_reproduced"],1)
        self.assertEqual(x["new_candidate_identities"],[B])
        self.assertEqual(x["new_candidates_on_gap_dates"],[B])
        self.assertTrue(x["annual_contains_all_known"])
        self.assertEqual(x["gap_sessions_certified"],0)
    def test_missing_known(self):
        x=v.profile(raw(["111/02/07","2330"]),LO,HI,{A,B},set())
        self.assertFalse(x["annual_contains_all_known"])
        self.assertEqual(x["known_not_reproduced"],[B])
    def test_no_match_is_not_absence(self):
        x=v.profile(json.dumps({"stat":v.NO_MATCH}).encode(),LO,HI,{A},{"2022-02-07"})
        self.assertTrue(x["exact_no_match"])
        self.assertFalse(x["annual_contains_all_known"])
        self.assertEqual(x["known_not_reproduced"],[A])
        self.assertEqual(x["gap_sessions_certified"],0)
    def test_outside_period_rejected(self):
        x=v.profile(raw(["111/02/07","2330"],["112/01/03","2332"]),LO,HI,{A},set())
        self.assertEqual(x["parse_status"],"outside_requested_period")
        self.assertEqual(x["distinct_candidate_identities"],0)
        self.assertFalse(x["annual_contains_all_known"])
    def test_duplicates_conserved(self):
        x=v.profile(raw(["111/02/07","2330"],["111/02/07","2330"]),LO,HI,{A},set())
        self.assertEqual(x["candidate_occurrences"],2)
        self.assertEqual(x["distinct_candidate_identities"],1)
    def test_empty_known_not_positive_control(self):
        x=v.profile(raw(),LO,HI,set(),set())
        self.assertFalse(x["annual_contains_all_known"])
        self.assertEqual(x["gap_sessions_certified"],0)
    def test_duplicate_json_keys(self):
        with self.assertRaises(ValueError):
            v.profile(b'{"stat":"OK","stat":"bad"}',LO,HI,{A},set())
    def test_tampered_parent(self):
        with patch.object(v.p,"read_bounded",return_value=b"{}"),self.assertRaisesRegex(ValueError,"V108A_PARENT_SHA"):
            v.parent_gate(None)

if __name__=="__main__":unittest.main()
