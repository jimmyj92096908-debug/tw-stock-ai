import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from datetime import date,timedelta
from scripts.v51_calendar_supplement import supplement,TARGETS,fetch_month
from tests.test_v51_calendar_reference_audit import payload
class Supplement(unittest.TestCase):
    def test_fixed_scope(self):
        with TemporaryDirectory() as root:
            called=[]
            def fake(month):
                called.append(month)
                day=date.fromisoformat(month+"-01")
                while day.weekday()>=5:
                    day+=timedelta(days=1)
                return payload([day.isoformat()])
            def compare(root,supplemental):
                self.assertEqual(len(list(supplemental.glob("*.response.json"))),13)
                return {}
            r=supplement(root,fetch=fake,pause=lambda n:None,compare=compare)
            self.assertEqual(called,list(TARGETS))
            self.assertEqual(r["status"],"SUPPLEMENT_DIAGNOSTIC_COMPLETE")
    def test_http_failure_stops(self):
        with self.assertRaises(ValueError):
            fetch_month("2020-01")
        with TemporaryDirectory() as root:
            def fail(month):
                raise ValueError("HTTP_STATUS")
            r=supplement(root,fetch=fail,pause=lambda n:None,compare=lambda *a,**k:{})
            self.assertEqual(r["http_request_attempts"],1)
            self.assertEqual(r["status"],"SUPPLEMENT_PARTIAL")
