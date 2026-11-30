import unittest
from scripts.v51_institutional_row_audit import row_check,integer,Audit,TWSE_FIELDS

class RowAudit(unittest.TestCase):
    def row(self):
        return ["2330","name",100,80,20,4,1,3,10,2,8,5,8,5,3,4,2,2,33]
    def test_arithmetic(self):
        r=self.row()
        self.assertEqual(row_check(r),("ARITHMETIC_MATCH",("2330",20,8,5)))
        r[18]=36
        self.assertEqual(row_check(r)[0],"TOTAL_ONLY_WITH_FOREIGN_DEALER")
        r[4]=21
        self.assertEqual(row_check(r)[0],"BUY_SELL_NET_MISMATCH")
        with self.assertRaises(ValueError):
            integer("1,2")
    def test_duplicate_and_exclusion(self):
        a=Audit()
        r=self.row()
        a.consume("twse","2025-01-02",{"date":"20250102","stat":"OK","fields":list(TWSE_FIELDS),"data":[r,r]})
        self.assertEqual(a.counts["twse"]["DUPLICATE_SECURITY"],2)
        r[0]="1589"
        self.assertEqual(row_check(r)[0],"EXCLUDED_SECURITY")
    def test_tpex_summary_does_not_hide_detail_schema(self):
        a=Audit()
        a.consume("tpex","2025-01-02",{"date":"114/01/02","stat":"ok","tables":[{"fields":[],"data":[]},{"fields":[{"title":"code"},{"title":"net"}],"data":[["8937",5]]}]})
        self.assertEqual(len(a.tpex_shapes),2)
        self.assertEqual(a.counts["tpex"]["body_date_status_match"],1)
        self.assertNotIn("8937",str(a.tpex_shapes))
