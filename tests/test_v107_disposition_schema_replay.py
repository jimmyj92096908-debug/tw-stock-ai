import unittest
from scripts import v107_disposition_schema_replay as v

def obj(rows=None):
    return {"stat":"ok","date":"20261123~20261127","tables":[
        {"title":"上櫃公布注意有價證券","fields":list(v.TP_ATT_FIELDS),
         "data":rows if rows is not None else [[1,"2221","大甲",12,"注意原因","115/11/27","113.00","25.17","link"]]}]}

class SchemaReplay(unittest.TestCase):
    def test_roc(self):
        self.assertEqual(v.roc("112/03/06"),"2023-03-06")
        self.assertEqual(v.roc("115/11/27"),"2026-11-27")
    def test_bad_date(self):
        for s in ("2026/11/27","115/11/31","115/1/2"):
            with self.assertRaises(ValueError):
                v.roc(s)
    def test_blank_fields_preserved(self):
        a=v.profile({"stat":"ok","tables":[{"fields":["代號","",None,{"name":"a"}],"data":[["2330",1,2,3]]}]})
        t=a["tables"][0]
        self.assertEqual(t["blank_field_indices"],[1])
        self.assertEqual(t["nonstring_field_indices"],[2,3])
        self.assertEqual(t["row_width_counts"],{"4":1})
        self.assertEqual(t["fields"][3],{"name":"a"})
    def test_row_drift_not_hidden(self):
        a=v.profile({"fields":["a"],"data":[["x"],["y","z"],{"x":1}]})
        self.assertEqual(a["tables"][0]["row_width_counts"],{"1":1,"2":1})
        self.assertEqual(a["tables"][0]["row_types"],{"list":2,"dict":1})
    def test_scope(self):
        a=v.attention_scope(obj(),"2026-11-23","2026-11-27")
        self.assertEqual(a["rows_by_announcement_date"],{"2026-11-27":1})
        self.assertFalse(a["publication_time_verified"])
        self.assertTrue(a["empty_days_not_certified"])
    def test_duplicate_preserved(self):
        x=obj();x["tables"][0]["data"]*=2
        a=v.attention_scope(x,"2026-11-23","2026-11-27")
        self.assertEqual(a["duplicate_security_date_rows"],1)
    def test_date_echo(self):
        x=obj();x["date"]="20261127"
        with self.assertRaisesRegex(ValueError,"DATE_ECHO"):
            v.attention_scope(x,"2026-11-23","2026-11-27")
    def test_outside_range(self):
        x=obj();x["tables"][0]["data"][0][5]="115/11/28"
        with self.assertRaisesRegex(ValueError,"DATE_OUT_OF_WINDOW"):
            v.attention_scope(x,"2026-11-23","2026-11-27")
    def test_schema_drift(self):
        x=obj();x["tables"][0]["fields"][5]="日期"
        with self.assertRaisesRegex(ValueError,"ATTENTION_SCHEMA"):
            v.attention_scope(x,"2026-11-23","2026-11-27")
    def test_excluded_not_counted_as_eligible(self):
        x=obj();x["tables"][0]["data"][0][1]="1589"
        a=v.attention_scope(x,"2026-11-23","2026-11-27")
        self.assertEqual(a["four_digit_nonexcluded_rows_not_roster_verified"],0)
        self.assertEqual(a["other_or_excluded_rows"],1)
    def test_empty_not_certified(self):
        a=v.attention_scope(obj([]),"2026-11-23","2026-11-27")
        self.assertEqual(a["rows"],0)
        self.assertTrue(a["empty_days_not_certified"])
    def test_json_duplicate_nonfinite(self):
        with self.assertRaisesRegex(ValueError,"JSON_DUPLICATE_KEY"):
            v.decode(b'{"a":1,"a":2}')
        with self.assertRaisesRegex(ValueError,"NONFINITE_JSON"):
            v.decode(b'{"a":NaN}')

if __name__=="__main__":
    unittest.main()
