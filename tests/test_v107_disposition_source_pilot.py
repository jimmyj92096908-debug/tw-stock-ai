import json
import unittest
from scripts import v107_disposition_source_pilot as v

def body(**kw):
    return json.dumps({"stat":"OK","fields":["公告日期","證券代號"],"data":[["112/03/06","2330"]]}|kw,ensure_ascii=False).encode()

class SourcePilot(unittest.TestCase):
    def test_all_eight_jobs(self):
        jobs=[v.job(m,k,a,b) for m,k in v.URLS for a,b in v.WINDOWS]
        self.assertEqual(len(jobs),8)
        self.assertEqual(len(set((u,p["startDate"]) for u,p in jobs)),8)
    def test_twse_date(self):
        u,p=v.job("twse","attention",*v.WINDOWS[0])
        self.assertEqual(p,{"startDate":"20230306","endDate":"20230310","response":"json"})
        self.assertTrue(u.endswith("/notice"))
    def test_tpex_candidate_date(self):
        u,p=v.job("tpex","disposition",*v.WINDOWS[1])
        self.assertEqual(p["startDate"],"115/11/23")
        self.assertTrue(u.endswith("/disposal"))
    def test_scope(self):
        with self.assertRaisesRegex(ValueError,"JOB_SCOPE"):
            v.job("twse","attention","2020-01-01","2020-01-02")
    def test_flat_table(self):
        a=v.inspect(body())
        self.assertEqual(a["tables"][0]["rows"],1)
        self.assertFalse(a["date_scope_verified"])
        self.assertFalse(a["schema_semantics_verified"])
    def test_nested_tables(self):
        a=v.inspect(json.dumps({"stat":"ok","tables":[{"fields":["a"],"data":[["b"]]}]}).encode())
        self.assertEqual(a["tables"][0]["first_row"],["b"])
    def test_empty_not_coverage(self):
        a=v.inspect(body(data=[]))
        self.assertTrue(a["no_rows_not_proof_of_no_notices"])
        self.assertIsNone(a["tables"][0]["first_row"])
    def test_changed_payload(self):
        self.assertNotEqual(v.inspect(body())["tables"][0]["data_sha256"],
            v.inspect(body(data=[["112/03/07","2330"]]))["tables"][0]["data_sha256"])
    def test_bad_status(self):
        with self.assertRaisesRegex(ValueError,"SOURCE_STATUS_REVIEW"):
            v.inspect(body(stat="error"))
    def test_width_and_fields(self):
        with self.assertRaisesRegex(ValueError,"ROW_WIDTH_REVIEW"):
            v.inspect(body(data=[["2330"]]))
        with self.assertRaisesRegex(ValueError,"FIELD_SCHEMA_REVIEW"):
            v.inspect(body(fields=[]))
    def test_duplicate_keys_and_nonfinite(self):
        with self.assertRaisesRegex(ValueError,"JSON_DUPLICATE_KEY"):
            v.inspect(b'{"stat":"OK","stat":"ok"}')
        with self.assertRaisesRegex(ValueError,"NONFINITE_JSON"):
            v.inspect(b'{"stat":"OK","x":NaN}')
    def test_no_table_or_oversize(self):
        with self.assertRaisesRegex(ValueError,"NO_RECOGNIZED_TABLE"):
            v.inspect(b'{"stat":"OK"}')
        with self.assertRaisesRegex(ValueError,"BODY_SIZE"):
            v.inspect(b"x"*(v.MAX+1))

if __name__=="__main__":
    unittest.main()
