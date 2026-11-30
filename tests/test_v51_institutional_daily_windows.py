import unittest
from datetime import date,timedelta
from scripts.v51_institutional_daily_windows import TPEX_FIELDS,tpex_rows,tpex_check,Windows,TWSE_FIELDS

class DailyWindows(unittest.TestCase):
    def row(self):
        return ["8937","name",100,80,20,4,1,3,104,81,23,10,2,8,8,5,3,4,2,2,12,7,5,33]
    def test_tpex_arithmetic(self):
        r=self.row()
        self.assertEqual(tpex_check(r),("ARITHMETIC_MATCH",("8937",20,8,5)))
        r[23]=36
        self.assertEqual(tpex_check(r)[0],"TOTAL_MISMATCH")
        r=self.row();r[8]=105;r[10]=24
        self.assertEqual(tpex_check(r)[0],"FOREIGN_COMPONENT_MISMATCH")
    def test_table(self):
        t={"date":"114/01/02","fields":list(TPEX_FIELDS),"columnNum":25,"data":[self.row()]}
        obj={"tables":[t,{}]}
        self.assertEqual(tpex_rows(obj,"2025-01-02"),[self.row()])
        obj["tables"][1]={"unexpected":1}
        with self.assertRaises(ValueError):
            tpex_rows(obj,"2025-01-02")
    def test_gap_resets_and_no_future(self):
        cal=[(date(2025,1,1)+timedelta(days=i)).isoformat() for i in range(42)]
        w=[]
        a=Windows(cal,on_window=lambda *r:w.append(r))
        for i,d in enumerate(cal):
            if i==20:
                continue
            t={"date":d,"fields":list(TPEX_FIELDS),"columnNum":25,"data":[self.row()]}
            a.consume("tpex",d,{"date":d,"stat":"ok","tables":[t,{}]})
        self.assertEqual([v[2] for v in w],[cal[19],cal[40],cal[41]])
        self.assertEqual(w[0][-1],(400,160,100))
    def test_duplicate(self):
        d="2025-01-02";a=Windows([d])
        t={"date":d,"fields":list(TPEX_FIELDS),"columnNum":25,"data":[self.row(),self.row()]}
        a.consume("tpex",d,{"date":d,"stat":"ok","tables":[t,{}]})
        self.assertEqual(a.report()["tpex"]["counts"]["DUPLICATE_SECURITY"],2)
