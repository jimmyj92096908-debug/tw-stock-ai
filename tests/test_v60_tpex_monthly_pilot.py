import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from scripts import v60_tpex_monthly_pilot as p

J={"stock_id":"6488","month":"2025-01","dates":["2025-01-03","2025-01-06","2025-01-07"]}
def fixture():
    return {"stat":"ok","tables":[{"title":"114年01月 6488 個股日成交資訊",
        "fields":["日 期","成交仟股","成交仟元","開盤","最高","最低","收盤","漲跌","筆數"],
        "data":[["114/01/03","10","1000","100","102","99","101","1","2"],
                ["114/01/06","0","0","--","--","--","--","--","0"]]}]}
def raw(obj):
    return json.dumps(obj).encode()

OFFICIAL_EMPTY = ('{"tables":[{"title":"個股日成交資訊","subtitle":"5481 新華 114年06月",'
    '"date":"20250601","data":[],"fields":["日 期","成交張數","成交仟元","開盤","最高","最低","收盤","漲跌","筆數"],'
    '"notes":[],"totalCount":0,"summary":[]}],"date":"20250601","code":"5481","name":"新華",'
    '"showListPriceNote":false,"showListPriceLink":false,"flagField":"張數","stat":"ok"}').encode()
EMPTY_JOB={"stock_id":"5481","month":"2025-06","dates":["2025-06-02"]}

class TpexMonthly(unittest.TestCase):
    def test_official_empty_requires_matching_identity_and_count(self):
        result=p.inspect(OFFICIAL_EMPTY,EMPTY_JOB)
        self.assertEqual(result["outcomes"],{"2025-06-02":{"status":"NO_ROW"}})
        for table,key,value in (
            (False,"code","5482"), (False,"name","其他"), (False,"date","20250602"),
            (True,"date","20250501"), (True,"subtitle","5481 新華 114年05月"),
            (True,"subtitle","5482 新華 114年06月"), (True,"subtitle","5481 新華 114年06月 2330"),
            (True,"totalCount",1), (True,"totalCount",False),
        ):
            with self.subTest(key=key,value=value):
                obj=json.loads(OFFICIAL_EMPTY)
                (obj["tables"][0] if table else obj)[key]=value
                with self.assertRaisesRegex(ValueError,"TITLE_IDENTITY|MONTH_ROWS"):
                    p.inspect(raw(obj),EMPTY_JOB)

    def test_replay_preserves_original_and_counts_only_network(self):
        with TemporaryDirectory() as tmp:
            root=Path(tmp)
            original=root/p.FOLDER
            original.mkdir()
            body=original/"tpex-5481-2025-06.response.json"
            proof=original/"tpex-5481-2025-06.receipt.json"
            body.write_bytes(OFFICIAL_EMPTY)
            receipt={"source":p.URL,"params":p.params(EMPTY_JOB),"raw_sha256":p.PARTIAL_BODY_SHA,
                     "size":len(OFFICIAL_EMPTY),"parent_report_sha256":p.PARENT_SHA}
            proof.write_bytes(raw(receipt))
            replay=p.replay_partial(root,EMPTY_JOB)
            dest=root/"resume"
            dest.mkdir()
            calls=[]
            def fetch(job):
                calls.append(job)
                return raw(fixture())
            result=p.capture(dest,[EMPTY_JOB,J],fetcher=fetch,replay=replay)
            self.assertEqual(calls,[J])
            self.assertEqual(result["http_request_attempts"],1)
            self.assertTrue(result["evidence"][0]["replayed_partial"])
            self.assertEqual((dest/body.name).read_bytes(),body.read_bytes())
            self.assertEqual(proof.read_bytes(),raw(receipt))
            body.write_bytes(OFFICIAL_EMPTY+b" ")
            with self.assertRaisesRegex(ValueError,"REPLAY_RECEIPT"):
                p.replay_partial(root,EMPTY_JOB)

    def test_source_units_and_missing(self):
        r=p.inspect(raw(fixture()),J)
        self.assertEqual(r["reported_volume_unit_field"],"成交仟股")
        self.assertEqual([v["status"] for v in r["outcomes"].values()],
            ["POSITIVE_VOLUME_PRICE_CANDIDATE","UNPRICED_OR_ZERO_VOLUME","NO_ROW"])
        self.assertEqual(r["outcomes"]["2025-01-03"]["raw_row"][1],"10")

    def test_identity_date_and_schema_fail(self):
        for change,pattern in ((lambda o:o["tables"][0].update(title="114年01月 2330"),"TITLE_IDENTITY"),
            (lambda o:o["tables"][0]["data"][0].__setitem__(0,"114/02/03"),"DATE_OR_DUPLICATE"),
            (lambda o:o["tables"][0]["fields"].__setitem__(1,"未知單位"),"FIELDS")):
            o=fixture()
            change(o)
            with self.assertRaisesRegex(ValueError,pattern):
                p.inspect(raw(o),J)

    def test_dedup_and_priority(self):
        groups={("twse","2025-01-03"):{"2330"},("tpex","2025-01-03"):{"6488","3105"},("tpex","2025-01-06"):{"6488"}}
        refs={(m,s,d):{(5,m,s,"2025-01-02")} for (m,d),ss in groups.items() for s in ss}
        jobs=p.targets(groups,refs,{("tpex","3105","2025-01-03")})
        self.assertEqual([j["stock_id"] for j in jobs],["3105","6488"])
        self.assertEqual(len(jobs[1]["dates"]),2)

    def test_invalid_response_preserved_and_stops(self):
        with TemporaryDirectory() as tmp:
            calls=[]
            def fetch(j):
                calls.append(j)
                return b'{"stat":"bad"}'
            r=p.capture(Path(tmp),[J,{**J,"stock_id":"3105"}],fetcher=fetch,pause=lambda _:None)
            self.assertEqual(r["status"],"V60_TPEX_MONTHLY_PILOT_PARTIAL")
            self.assertEqual(r["http_request_attempts"],1)
            self.assertEqual(r["outcome_counts"],{"BLOCKED":3})
            self.assertTrue((Path(tmp)/"tpex-6488-2025-01.response.json").is_file())
