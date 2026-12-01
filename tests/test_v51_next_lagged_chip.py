import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from cryptography.exceptions import InvalidTag
from scripts.v51_next_lagged_chip import chip_for,seal,open_state,query,roll,envelope,SIGNAL

class NextLaggedChip(unittest.TestCase):
    def test_seed_volume_normalization(self):
        r={"market":"twse","stock_id":"2330","raw20":[[str(i),100,100,100] for i in range(19)]+[[SIGNAL,100,100,100]]}
        self.assertEqual(chip_for(r,{("twse","2330"):(20,40,-20)}),["twse","2330",[.01,.02,-.01]])
        self.assertIsNone(chip_for(r,{}))
        r["raw20"][0][3]=0
        self.assertIsNone(chip_for(r,{("twse","2330"):(20,40,-20)}))
    def test_state_seal_tamper_and_no_overwrite(self):
        with tempfile.TemporaryDirectory() as d:
            path=Path(d)/"chip.v51seed"
            secret=b"x"*32
            obj={"date":SIGNAL,"rows":[1,2,3]}
            seal(path,secret,obj)
            self.assertEqual(open_state(path.read_bytes(),secret),obj)
            with self.assertRaises(ValueError):
                seal(path,secret,obj)
            blob=bytearray(path.read_bytes())
            blob[-1]^=1
            with self.assertRaises(InvalidTag):
                open_state(bytes(blob),secret)
    def test_fixed_source_scope(self):
        self.assertEqual(query("twse",None),{"date":"20261130","selectType":"ALLBUT0999","response":"json"})
        with self.assertRaisesRegex(ValueError,"NEXT_CHIP_IDENTITY"):
            envelope("twse",{},None)
    def test_missing_market_blocks(self):
        with self.assertRaisesRegex(ValueError,"NEXT_WINDOW_CALENDAR"):
            roll(None,[SIGNAL],{}, {}, {})
