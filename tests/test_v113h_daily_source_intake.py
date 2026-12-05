import hashlib
import json
import unittest
from datetime import datetime,timezone
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock,patch
from scripts import v113h_daily_source_intake as h

AFTER=datetime(2026,12,7,12,0,tzinfo=timezone.utc)
BEFORE=datetime(2026,12,7,11,59,tzinfo=timezone.utc)

class Intake(unittest.TestCase):
    def test_nine_jobs_and_date_scope(self):
        for day in (h.DAY,"2026-12-04"):
            jobs=h.plan(day)
            self.assertEqual(len(jobs),9)
            self.assertEqual({k[0] for k in jobs},{day})
            self.assertEqual(sum(k[2]=="institutional" for k in jobs),2)
            self.assertTrue(all(url.startswith("https://") for url,_ in jobs.values()))
        with self.assertRaisesRegex(ValueError,"INTAKE_DATE_SCOPE"):h.plan("2026-12-08")

    def test_time_gate(self):
        for stamp in (BEFORE,datetime(2026,12,5,12,tzinfo=timezone.utc)):
            with self.assertRaisesRegex(ValueError,"CAPTURE_NOT_YET_ALLOWED"):h.gate(h.DAY,stamp)
        self.assertEqual(h.gate(h.DAY,AFTER).hour,20)
        with self.assertRaisesRegex(ValueError,"CAPTURE_SCOPE"):h.gate(h.DAY,datetime(2026,12,7,21))

    def test_no_early_request_or_directory(self):
        with TemporaryDirectory() as t:
            dest=Path(t)/"capture";fetch=Mock()
            with self.assertRaisesRegex(ValueError,"CAPTURE_NOT_YET_ALLOWED"):
                h.capture(dest,h.DAY,fetcher=fetch,clock=lambda:BEFORE)
            fetch.assert_not_called()
            self.assertFalse(dest.exists())

    def test_bounded_capture_and_receipt_readback(self):
        with TemporaryDirectory() as t:
            dest=Path(t)/"capture";fetch=Mock(return_value=b'{}');pause=Mock()
            rows,n=h.capture(dest,h.DAY,fetcher=fetch,pause=pause,clock=lambda:AFTER,
                inspector=lambda k,b:{"status":"PARSED_DATED_QUOTE","rows":500})
            self.assertEqual((n,len(rows),fetch.call_count,pause.call_count),(9,9,9,8))
            self.assertTrue(all(c.args==(h.w.INTERVAL,) for c in pause.call_args_list))
            for k in h.plan(h.DAY):
                rec=json.loads((dest/("-".join(k)+".receipt.json")).read_text(encoding="utf-8"))
                self.assertEqual(h.read_receipt(dest,k,rec),b'{}')
            with self.assertRaises(FileExistsError):
                h.capture(dest,h.DAY,fetcher=fetch,clock=lambda:AFTER)
            self.assertEqual(fetch.call_count,9)

    def test_stop_preserve_invalid_body(self):
        with TemporaryDirectory() as t:
            dest=Path(t)/"capture";fetch=Mock(return_value=b'{}')
            inspect=Mock(side_effect=[{"status":"PARSED_DATED_QUOTE","rows":500},ValueError("SOURCE_SCHEMA")])
            rows,n=h.capture(dest,h.DAY,fetcher=fetch,inspector=inspect,clock=lambda:AFTER,pause=lambda _:None)
            self.assertEqual(n,2)
            self.assertEqual([r["status"] for r in rows[1:]],["SOURCE_REVIEW"]+["MISSING_OR_NOT_REQUESTED"]*7)
            self.assertEqual(len(list(dest.glob("*.response.json"))),2)
            self.assertEqual(h.report(h.DAY,rows,n,"EXPLICIT_DATED_CAPTURE",False)["status"],"V113H_SOURCE_REVIEW")

    def test_receipt_tamper(self):
        with TemporaryDirectory() as t:
            folder=Path(t);key=next(iter(h.plan(h.DAY)));url,params=h.plan(h.DAY)[key]
            raw=b'{}';path=folder/("-".join(key)+".response.json");path.write_bytes(raw)
            rec={"source":url,"params":params,"size":len(raw),"raw_sha256":hashlib.sha256(raw).hexdigest(),
                "captured_at_utc":AFTER.isoformat()}
            self.assertEqual(h.read_receipt(folder,key,rec),raw)
            with self.assertRaisesRegex(ValueError,"DAILY_RECEIPT_REQUEST"):h.read_receipt(folder,key,{**rec,"params":{}})
            path.write_bytes(b'[]')
            with self.assertRaisesRegex(ValueError,"DAILY_RECEIPT_HASH"):h.read_receipt(folder,key,rec)

    def test_decode_rejects_incomplete_roster(self):
        with self.assertRaisesRegex(ValueError,"DAILY_RECEIPT_ROSTER"):
            h.decode(h.DAY,Path("."),[])

if __name__=="__main__":unittest.main()
