import unittest
from tempfile import TemporaryDirectory
from pathlib import Path
from scripts import v60_validation_monthly_remainder as m

def job(s):
    return {"stock_id":s,"month":"2025-01","dates":["2025-01-03"],"edge_keys":1,"affected_labels":1}

class MonthlyRemainder(unittest.TestCase):
    def test_no_duplicate_or_cached_fetch(self):
        jobs=[job(s) for s in ("2330","2317","2303")]
        cache={(j["stock_id"],j["month"]):({"2025-01-03":"no_matched_month"},0) for j in jobs}
        cache["2317","2025-01"]=({"2025-01-03":"unpriced_or_invalid_row"},1)
        selected,cached=m.select(jobs,cache,{m.stem(jobs[0])})
        self.assertEqual(selected,[jobs[2]])
        self.assertEqual(cached[0]["stock_id"],"2317")

    def test_scope_and_limit(self):
        jobs=[job(str(2000+i)) for i in range(25)]
        cache={(j["stock_id"],j["month"]):({"2025-01-03":"no_matched_month"},0) for j in jobs}
        with self.assertRaisesRegex(ValueError,"MONTH2_LIMIT"):
            m.select(jobs,cache,{})
        with self.assertRaisesRegex(ValueError,"MONTH2_PRIOR_SCOPE"):
            m.select(jobs,cache,{"unknown"})

    def test_stop_on_no_data_and_preserve(self):
        with TemporaryDirectory() as tmp:
            calls=[]
            def fetch(s,month):
                calls.append(s)
                return b'{"stat":"no data"}'
            r=m.capture(Path(tmp),[job("2330"),job("2317")],fetcher=fetch,pause=lambda _:None)
            self.assertEqual(calls,["2330"])
            self.assertEqual(r["status"],"V60_TWSE_MONTHLY_REMAINDER_PARTIAL")
            self.assertEqual(r["unattempted_gap_keys"],1)
            self.assertTrue((Path(tmp)/"twse-2330-2025-01.response.json").exists())

    def test_transport_failure_stops(self):
        with TemporaryDirectory() as tmp:
            def fetch(*args):
                raise OSError("network")
            r=m.capture(Path(tmp),[job("2330"),job("2317")],fetcher=fetch,pause=lambda _:None)
            self.assertEqual(r["http_request_attempts"],1)
            self.assertEqual(r["outcome_counts"],{"BLOCKED":1})
