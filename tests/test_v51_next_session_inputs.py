import base64
import hashlib
import unittest
from unittest.mock import patch
from types import SimpleNamespace
import numpy as np
from scripts.v51_next_session_inputs import new_chip,normalized_rows,verify_tail,roll_windows,CHIP_DAY

class NextSessionInputs(unittest.TestCase):
    def setUp(self):
        self.raw=b'{"stat":"OK","date":"20261127"}'
        self.obj={"market":"twse","requested_date":CHIP_DAY,
                  "url":"https://www.twse.com.tw/rwd/zh/fund/T86?date=20261127&selectType=ALLBUT0999&response=json",
                  "sha256":hashlib.sha256(self.raw).hexdigest(),"size_bytes":len(self.raw),
                  "raw_base64":base64.b64encode(self.raw).decode(),
                  "captured_at_utc":"2026-11-27T08:00:00+00:00"}
    def test_new_chip(self):
        with patch("scripts.v51_next_session_inputs.inspect",return_value={"ARITHMETIC_MATCH":1000}):
            self.assertEqual(new_chip("twse",self.obj,None)[0]["date"],"20261127")
    def test_new_chip_rejects_wrong_source_or_hash(self):
        for obj in (dict(self.obj,url=self.obj["url"].replace("20261127","20261130")),
                    dict(self.obj,sha256="bad"),dict(self.obj,market="tpex"),
                    dict(self.obj,url=self.obj["url"]+"&date=20261127")):
            with self.assertRaises(ValueError):
                new_chip("twse",obj,None)
    def test_normalization_exact_lag_and_roster(self):
        a,b=("twse","2330"),("tpex","6488")
        c=SimpleNamespace(calendar=[str(i) for i in range(19)]+[CHIP_DAY],
                          bars={a:np.ones((20,3),dtype=np.int64)*100,
                                b:np.ones((20,3),dtype=np.int64)*100})
        self.assertEqual(normalized_rows(c,{a:(20,40,-20),b:(20,40,-20)},{a:True}),
                         [["twse","2330",[.01,.02,-.01]]])
    def test_reject_incomplete_window_and_prior(self):
        with self.assertRaises(ValueError):
            roll_windows(None,[CHIP_DAY],{"twse":{},"tpex":{}})
        with self.assertRaisesRegex(ValueError,"TAIL_REPLAY_DRIFT"):
            verify_tail({})
