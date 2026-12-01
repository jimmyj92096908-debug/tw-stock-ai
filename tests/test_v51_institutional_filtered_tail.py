import base64
import hashlib
import unittest
from unittest.mock import patch
from scripts.v51_institutional_filtered_tail import filtered_body,DATES

class FilteredTail(unittest.TestCase):
    def setUp(self):
        self.d=DATES[0]
        self.raw=b'{"date":"20261120","stat":"OK"}'
        self.sha=hashlib.sha256(self.raw).hexdigest()
        self.obj={"market":"twse","requested_date":self.d,"raw_base64":base64.b64encode(self.raw).decode(),
                  "sha256":self.sha,"size_bytes":len(self.raw),"captured_at_utc":"2026-11-28T00:00:00+00:00",
                  "url":"https://www.twse.com.tw/rwd/zh/fund/T86?date=20261120&selectType=ALLBUT0999&response=json"}
    def test_exact_filtered(self):
        with patch("scripts.v51_institutional_filtered_tail.inspect",return_value={"ARITHMETIC_MATCH":1087}):
            body,counts=filtered_body(self.d,self.obj,self.sha,1087)
        self.assertEqual(body["date"],"20261120")
        self.assertEqual(counts["ARITHMETIC_MATCH"],1087)
    def test_url_and_duplicate(self):
        for url in (self.obj["url"].replace("ALLBUT0999","ALL"),self.obj["url"]+"&date=20261120",
                    self.obj["url"].replace("https:","http:"),self.obj["url"].replace("www.twse.com.tw","example.org")):
            with self.assertRaisesRegex(ValueError,"FILTERED_URL"):
                filtered_body(self.d,dict(self.obj,url=url),self.sha,1087)
    def test_pins_and_time(self):
        for obj in (dict(self.obj,sha256="bad"),dict(self.obj,size_bytes=0),
                    dict(self.obj,requested_date=DATES[1]),dict(self.obj,captured_at_utc="2026-11-28T00:00:00")):
            with self.assertRaises(ValueError):
                filtered_body(self.d,obj,self.sha,1087)
        with self.assertRaisesRegex(ValueError,"FILTERED_BODY_HASH"):
            filtered_body(self.d,self.obj,"bad",1087)
    def test_count_drift(self):
        with patch("scripts.v51_institutional_filtered_tail.inspect",return_value={"ARITHMETIC_MATCH":1086}):
            with self.assertRaisesRegex(ValueError,"FILTERED_COUNT"):
                filtered_body(self.d,self.obj,self.sha,1087)
