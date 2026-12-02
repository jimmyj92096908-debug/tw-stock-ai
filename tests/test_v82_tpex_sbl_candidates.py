import csv
import io
import unittest
from scripts.v82_tpex_sbl_candidates import FIELDS,parse,report_day,compare

def row(s="8937",d="115/12/02"):
    return [d,s,"測試","10","0","0","0","10","100","100","20","5","-2","113","50",""]

def body(rows=None,fields=FIELDS,encoding="utf-8-sig"):
    stream=io.StringIO()
    w=csv.writer(stream)
    w.writerow(fields)
    w.writerows((rows if rows is not None else [row()])+[row("ETF"+str(i)) for i in range(100)])
    return stream.getvalue().encode(encoding)

class TpexSbl(unittest.TestCase):
    def test_dates(self):
        for d in ("115/12/02","2026/12/02","1151202","20261202","2026-12-02"):
            self.assertEqual(report_day(d),"2026-12-02")
        with self.assertRaises(ValueError):
            report_day("115/12/01")
    def test_candidate(self):
        a,m=parse(body(),{"8937":"tpex","3290":"tpex","2330":"twse"})
        self.assertEqual(a[0]["market"],"tpex")
        self.assertEqual(a[0]["values"],["0.13000000","0.20000000","0.05000000","0.91869919"])
        self.assertEqual(m["blocked_counts"]["NO_SOURCE_ROW"],1)
    def test_big5(self):
        a,m=parse(body(encoding="cp950"),{"8937":"tpex"})
        self.assertEqual(len(a),1)
    def test_header_drift(self):
        f=list(FIELDS)
        f[12]="其他"
        with self.assertRaisesRegex(ValueError,"TP_SBL_HEADER"):
            parse(body(fields=f),{"8937":"tpex"})
    def test_nonroster_wrong_date(self):
        with self.assertRaises(ValueError):
            parse(body([row("9999","115/12/01")]),{"8937":"tpex"})
    def test_duplicate(self):
        with self.assertRaisesRegex(ValueError,"TP_SBL_DUPLICATE"):
            parse(body([row(),row()]),{"8937":"tpex"})
    def test_bad_balance(self):
        a=row()
        a[13]="114"
        rows,m=parse(body([a]),{"8937":"tpex"})
        self.assertEqual(rows,[])
        self.assertEqual(m["blocked_counts"]["SBL_BALANCE_RECONCILIATION"],1)
    def test_missing_adjustment(self):
        a=row()
        a[12]="-"
        rows,m=parse(body([a]),{"8937":"tpex"})
        self.assertEqual(rows,[])
        self.assertEqual(m["blocked_counts"]["SBL_MISSING_BALANCE"],1)
    def test_compare_all_categories(self):
        pairs=[(1,1),(0,0),(1,1000),(1000,1),(2,3),(None,4)]
        c=[{"market":"tpex","stock_id":str(i),"reported_balances":{"short":a}}
           for i,(a,b) in enumerate(pairs)]
        s=[{"market":"tpex","stock_id":str(i),"margin_short_balance":b}
           for i,(a,b) in enumerate(pairs)]
        s.append({"market":"twse","stock_id":"0","margin_short_balance":1})
        self.assertEqual(compare(c,s),{k:1 for k in ("EQUAL_NONZERO","BOTH_ZERO_UNINFORMATIVE",
            "SBL_1000_TIMES_CREDIT","CREDIT_1000_TIMES_SBL","OTHER_DIFFERENCE",
            "MISSING_BALANCE","NO_CREDIT_CANDIDATE")})
    def test_width(self):
        with self.assertRaisesRegex(ValueError,"TP_SBL_ROW_WIDTH"):
            parse(body([row()[:-1]]),{"8937":"tpex"})
    def test_reordered_header(self):
        stream=io.StringIO()
        w=csv.writer(stream)
        w.writerow(list(reversed(FIELDS)))
        w.writerows([list(reversed(row()))]+[list(reversed(row("ETF"+str(i)))) for i in range(100)])
        a,m=parse(stream.getvalue().encode(),{"8937":"tpex"})
        self.assertEqual(a[0]["balance"],113)

if __name__=="__main__":
    unittest.main()
