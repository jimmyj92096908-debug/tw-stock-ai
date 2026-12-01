import unittest
import base64
import hashlib
import json
from unittest.mock import patch
from scripts.v51_institutional_tail_cache import envelope,check_prior

class TailCache(unittest.TestCase):
    def setUp(self):
        self.raw=b'{"date":"20261120","stat":"OK"}'
        self.obj={"raw_base64":base64.b64encode(self.raw).decode(),
                  "sha256":hashlib.sha256(self.raw).hexdigest(),
                  "url":"https://www.twse.com.tw/rwd/zh/fund/T86?date=20261120&selectType=ALL&response=json",
                  "market":"twse","date":"2026-11-20"}
    def test_bound_body(self):
        with patch("scripts.v51_institutional_tail_cache.inspect",return_value={"ARITHMETIC_MATCH":900}):
            sha,body,counts=envelope("twse","2026-11-20",self.obj,None)
        self.assertEqual(sha,self.obj["sha256"])
        self.assertEqual(body["date"],"20261120")
        self.assertEqual(counts["ARITHMETIC_MATCH"],900)
    def test_wrong_digest_or_missing_bytes(self):
        for r in (dict(self.obj,sha256="bad"),{"date":"2026-11-20"}):
            with self.assertRaises(ValueError):
                envelope("twse","2026-11-20",r,None)
    def test_wrong_endpoint_and_date(self):
        for r in (dict(self.obj,url=self.obj["url"].replace("/fund/T86","/afterTrading/MI_INDEX")),
                  dict(self.obj,url=self.obj["url"]+"&date=20261120"),
                  dict(self.obj,date="2026-11-23")):
            with self.assertRaises(ValueError):
                envelope("twse","2026-11-20",r,None)
    def test_small_or_rejected_market(self):
        with patch("scripts.v51_institutional_tail_cache.inspect",return_value={"ARITHMETIC_MATCH":499}):
            with self.assertRaisesRegex(ValueError,"IMPLAUSIBLY_SMALL"):
                envelope("twse","2026-11-20",self.obj,None)
    def test_prior_pin(self):
        with self.assertRaisesRegex(ValueError,"PRIOR_BRIDGE_DRIFT"):
            check_prior({})
