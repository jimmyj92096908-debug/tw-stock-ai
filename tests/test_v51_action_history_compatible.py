import json
import unittest
from scripts.v51_action_history_compatible import compatible
from scripts.v51_action_history_pilot import plan

def raw(status="ok",day="111/06/01",rows=True):
    return json.dumps({"stat":status,"tables":[{"fields":["股票代號","資料日期","權/息"],
        "data":[["3105",day,"息"]] if rows else []}]}).encode()

class Compatible(unittest.TestCase):
    def test_exact_market_token(self):
        st,found,n=compatible(raw(),plan()[0],"unverified_status")
        self.assertEqual(st,"parsed_nonempty")
        self.assertEqual(found[0][0][:3],("tpex","3105","2022-06-01"))
        self.assertEqual(n,1)
        self.assertIsNone(compatible(raw(),plan()[2],"unverified_status"))
        for status in ("error","Ok","OK","ok "):
            self.assertIsNone(compatible(raw(status),plan()[0],"unverified_status"))
        self.assertIsNone(compatible(raw(),plan()[0],"parsed_nonempty"))
    def test_outside_and_malformed(self):
        with self.assertRaises(ValueError):
            compatible(raw(day="111/07/01"),plan()[0],"unverified_status")
        with self.assertRaises(ValueError):
            compatible(b'{"stat":"ok"}',plan()[0],"unverified_status")
    def test_empty_table_only_candidate_absence(self):
        st,found,n=compatible(raw(rows=False),plan()[0],"unverified_status")
        self.assertEqual((st,found,n),("parsed_no_candidate",[],0))
