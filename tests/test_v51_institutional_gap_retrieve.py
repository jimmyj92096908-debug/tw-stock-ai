import json
import unittest
from tempfile import TemporaryDirectory
from pathlib import Path
from scripts.v51_institutional_gap_retrieve import pilot,parameters,inspect,DATES,BATCH_SHA,OUTPUT,tpex_template,format_date,DATE_FORMATS,URLS
from scripts.v51_institutional_daily_windows import TPEX_FIELDS,TWSE_FIELDS

def body(m,d):
    if m=="twse":
        return json.dumps({"date":d,"stat":"OK","fields":TWSE_FIELDS,
             "data":[["2330","name",100,80,20,4,1,3,10,2,8,5,8,5,3,4,2,2,33]]}).encode()
    return json.dumps({"date":d,"stat":"ok","tables":[{"date":d,"fields":TPEX_FIELDS,"columnNum":25,
             "data":[["8937","name",100,80,20,4,1,3,104,81,23,10,2,8,8,5,3,4,2,2,12,7,5,33]]},{}]}).encode()

class Retrieve(unittest.TestCase):
    def test_all_date_formats_roundtrip(self):
        from scripts.v51_institutional_cache_replay import iso
        d="2024-02-29"
        expected=("2024-02-29","2024/02/29","20240229","113-02-29","113/02/29","1130229")
        for fmt,value in zip(DATE_FORMATS,expected):
            self.assertEqual(format_date(d,fmt),value)
            self.assertEqual(iso(value),d)
            self.assertEqual(parameters("tpex",d,({"type":"Daily"},fmt))["date"],value)
        with self.assertRaises(ValueError):
            format_date(d,"unknown")
    def test_real_template_reader_roc_formats_and_drift(self):
        from urllib.parse import urlencode
        with TemporaryDirectory() as tmp:
            root=Path(tmp)
            folder=root/"v3-tpex-institutional-official-cache"
            folder.mkdir()
            ds=("2022-12-02","2025-01-02","2026-11-19")
            for fmt in DATE_FORMATS:
                for d in ds:
                    url=URLS["tpex"]+"?"+urlencode({"date":format_date(d,fmt),"type":"Daily"})
                    (folder/(d+".json")).write_text(json.dumps({"url":url}),encoding="utf-8")
                self.assertEqual(tpex_template(root),({"type":"Daily"},fmt))
            d=ds[-1]
            (folder/(d+".json")).write_text(json.dumps({"url":URLS["tpex"]+"?date=2026-11-19&type=Daily"}),encoding="utf-8")
            with self.assertRaisesRegex(ValueError,"TPEX_TEMPLATE_DRIFT"):
                tpex_template(root)

    def test_parameters_and_date(self):
        self.assertEqual(parameters("twse",DATES[0],None)["date"],"20230630")
        self.assertEqual(parameters("tpex",DATES[0],({"type":"Daily"},"slash"))["date"],"2023/06/30")
        self.assertEqual(inspect(body("twse",DATES[0]),"twse",DATES[0])["ARITHMETIC_MATCH"],1)
        with self.assertRaises(ValueError):
            inspect(body("tpex",DATES[0]),"tpex",DATES[1])
    def test_full_batch_and_no_overwrite(self):
        with TemporaryDirectory() as tmp:
            root=Path(tmp);calls=[]
            def get(m,p):
                calls.append((m,p))
                d=next(d for d in DATES if d.replace("-","")==p["date"]) if m=="twse" else p["date"]
                return body(m,d)
            args=dict(fetcher=get,pause=lambda _:None,preflight=lambda *_:{"selected_dates":DATES,"batch_date_sha256":BATCH_SHA},template_reader=lambda _:({},"iso"))
            r=pilot(root,list(DATES),**args)
            self.assertEqual(r["both_market_admitted_dates"],24)
            self.assertEqual(len(calls),48)
            self.assertTrue((root/OUTPUT/"report.json").is_file())
            with self.assertRaises(FileExistsError):
                pilot(root,list(DATES),**args)
            self.assertEqual(len(calls),48)
    def test_failure_stops_market(self):
        with TemporaryDirectory() as tmp:
            def get(m,p):
                if m=="twse":
                    raise ValueError("HTTP_STATUS_429")
                return body(m,p["date"])
            r=pilot(Path(tmp),list(DATES),fetcher=get,pause=lambda _:None,
                    preflight=lambda *_:{"selected_dates":DATES,"batch_date_sha256":BATCH_SHA},
                    template_reader=lambda _:({},"iso"))
            self.assertEqual(r["http_request_attempts"],25)
            self.assertEqual(r["both_market_admitted_dates"],0)
            self.assertEqual(r["status"],"INSTITUTIONAL_GAP_PILOT_PARTIAL")
