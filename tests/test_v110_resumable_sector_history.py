import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from scripts import v110_resumable_sector_history as v

DAYS=["2024-06-03","2024-06-04","2024-06-05","2024-06-06"]
BENCH=v.a.e.c.D("21000.50")
def raw(day,benchmark="21000.50"):
    return json.dumps({"stat":"OK","date":day.replace("-",""),"tables":[
        {"title":"價格指數(臺灣證券交易所)","fields":["指數","收盤指數"],
         "data":[[v.a.BENCHMARK,benchmark]]+[[s+"類指數","100"] for s in v.a.SECTORS[:12]]+
                [["電子工業類指數","500"]]}]},ensure_ascii=False).encode()
def receipt(day,data):
    return {"date":day,"source":v.a.URL,"params":v.a.params(day),"captured_at_utc":"2026-12-04T12:00:00+00:00",
            "bytes":len(data),"sha256":v.p.sha(data)}
def prior(day):
    data=raw(day);rec=receipt(day,data)
    return rec,v.check(rec,data,day,BENCH)
def disk(_):return type("Disk",(),{"free":2**40})()

class SectorHistory(unittest.TestCase):
    def test_pins_and_gate(self):
        for h in (v.PILOT_SHA,*v.PILOT_HASHES):self.assertRegex(h,r"^[a-f0-9]{64}$")
        with patch.object(v.p,"read_bounded",return_value=b"{}"),self.assertRaisesRegex(ValueError,"PILOT_SHA"):
            v.gate(Path("."),{})
    def test_receipt_identity(self):
        day=DAYS[0];data=raw(day);rec=receipt(day,data)
        self.assertEqual(v.check(rec,data,day,BENCH)["sector_count"],12)
        for x in ({**rec,"date":DAYS[1]},{**rec,"sha256":"0"*64},{**rec,"params":{}},{**rec,"bytes":0}):
            with self.assertRaisesRegex(ValueError,"RECEIPT_PARITY"):v.check(x,data,day,BENCH)
        with self.assertRaisesRegex(ValueError,"UTC"):
            v.check({**rec,"captured_at_utc":"2026-12-04T12:00:00+08:00"},data,day,BENCH)
    def test_cache_read_and_tamper(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder=Path(tmp)/DAYS[0]
            rec,x=v.save_job(folder,DAYS[0],BENCH,raw(DAYS[0]))
            self.assertEqual(v.read_job(folder,DAYS[0],BENCH),(rec,x))
            (folder/"source.raw").write_bytes(b"{}")
            with self.assertRaisesRegex(ValueError,"RECEIPT_PARITY"):v.read_job(folder,DAYS[0],BENCH)
    def test_incomplete_job(self):
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaisesRegex(ValueError,"INCOMPLETE_JOB_REVIEW"):v.read_job(Path(tmp),DAYS[0],BENCH)
    def test_resume_and_prefix(self):
        idx=dict.fromkeys(DAYS,BENCH);saved={DAYS[0]:prior(DAYS[0]),DAYS[-1]:prior(DAYS[-1])};calls=[]
        def fetch(day):calls.append(day);return raw(day)
        with tempfile.TemporaryDirectory() as tmp:
            store=Path(tmp);kw=dict(fetcher=fetch,pause=lambda _:None,disk_usage=disk)
            x=v.batch(store,DAYS,idx,saved,1,**kw)
            self.assertEqual((x["matched_dates"],x["contiguous_matched_prefix_sessions"]),(3,2))
            self.assertEqual(x["previous_saved_dates"],2)
            y=v.batch(store,DAYS,idx,saved,1,**kw)
            self.assertEqual(y["status"],"V110B_HISTORY_COMPLETE")
            self.assertEqual(y["sector_candidate_rows"],48)
            self.assertEqual(y["unclassified_label_session_counts"],{"電子工業類指數":4})
            self.assertEqual(y["contiguous_matched_prefix_sessions"],4)
            self.assertEqual(calls,DAYS[1:3])
            z=v.batch(store,DAYS,idx,saved,24,**kw)
            self.assertEqual(z["http_request_attempts"],0)
            self.assertEqual(y["manifest"],z["manifest"])
    def test_source_review_is_sticky(self):
        calls=[]
        def fetch(day):calls.append(day);return raw(day,"1")
        with tempfile.TemporaryDirectory() as tmp:
            store=Path(tmp);kw=dict(fetcher=fetch,pause=lambda _:None,disk_usage=disk)
            idx=dict.fromkeys(DAYS,BENCH)
            x=v.batch(store,DAYS,idx,{},24,**kw)
            self.assertEqual(x["status"],"V110B_SOURCE_REVIEW")
            self.assertEqual(x["manifest"][0]["review"]["error_code"],"TAIEX_CLOSE_PARITY")
            y=v.batch(store,DAYS,idx,{},24,**kw)
            self.assertEqual(y["http_request_attempts"],0)
            self.assertEqual(calls,DAYS[:1])
    def test_transport_failure(self):
        def fetch(day):raise OSError("test")
        with tempfile.TemporaryDirectory() as tmp:
            x=v.batch(Path(tmp),DAYS,dict.fromkeys(DAYS,BENCH),{},24,fetcher=fetch,disk_usage=disk)
            self.assertEqual(x["stop_reason"],"TRANSPORT_OSError")
            self.assertEqual(x["saved_dates"],0)
    def test_capacity_and_budget(self):
        with tempfile.TemporaryDirectory() as tmp:
            store=Path(tmp);idx=dict.fromkeys(DAYS,BENCH)
            with self.assertRaisesRegex(ValueError,"REQUEST_BUDGET"):v.batch(store,DAYS,idx,{},25)
            x=v.batch(store,DAYS,idx,{},1,fetcher=lambda _:self.fail("network"),disk_usage=lambda _:type("Disk",(),{"free":0})())
            self.assertEqual(x["stop_reason"],"CAPACITY_LIMIT")
            self.assertEqual(x["http_request_attempts"],0)
    def test_unexpected_job(self):
        with tempfile.TemporaryDirectory() as tmp:
            store=Path(tmp);(store/"unknown").mkdir()
            with self.assertRaisesRegex(ValueError,"UNEXPECTED_CACHE_JOB"):v.batch(store,DAYS,dict.fromkeys(DAYS,BENCH),{},0)
    def test_offline_replay(self):
        with tempfile.TemporaryDirectory() as tmp:
            x=v.batch(Path(tmp),DAYS,dict.fromkeys(DAYS,BENCH),{DAYS[0]:prior(DAYS[0])},0,fetcher=lambda _:self.fail("network"))
            self.assertEqual(x["http_request_attempts"],0)
            self.assertEqual(x["pilot_dates_replayed"],1)
            self.assertEqual(x["sector_candidate_rows"],12)
if __name__=="__main__":unittest.main()
