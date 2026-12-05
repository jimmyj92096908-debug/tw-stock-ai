import unittest
from decimal import Decimal
from scripts import v113e1_entry_evidence_audit as a

def fixture(m="twse",day=None):
    s="2330" if m=="twse" else "6488"
    k=m,s;day=day or a.d.DATES[0]
    selected=[{"stock_id":s,"rank":1,"score":.01}]
    i=a.d.DATES.index(day)
    w={"market":m,"signal_date":day,"horizon":5,
        "entry_date_candidate":a.d.DATES[i+1] if i+1<len(a.d.DATES) else None,
        "endpoint_date_candidate":None,"settled":False,"net_return":None,
        "selected":selected,"selection_count":1,"selected_sha256":a.v.a.digest(selected),
        "primary_stride_arm":i==0}
    b={"market":m,"stock_id":s,"open":100.,"high":103.,"low":98.,"close":101.,"volume":1000}
    sources={x:{"affected":set(),"prices":{("twse","quote"):{k:dict(b)},
        ("tpex","full"):{k:dict(b)},("tpex","regular"):{k:dict(b)}}} for x in a.d.DATES}
    return w,sources,k

class Evidence(unittest.TestCase):
    def test_known_open_only_no_settlement(self):
        w,s,k=fixture();r=a.inspect_window(w,s)
        self.assertEqual(r["counts"],{"OPEN_QUOTE_CANDIDATE_ONLY":1})
        row=r["rows"][0]
        self.assertEqual(row["entry_quote"]["open_price_units"],1000000)
        self.assertFalse(row["actual_fill_verified"])
        self.assertIsNone(row["net_return"])
        self.assertFalse(r["settled"])

    def test_future_entry_no_quote_lookup(self):
        w,s,k=fixture(day=a.d.DATES[-1])
        r=a.inspect_window(w,{})
        self.assertEqual(r["counts"],{"ENTRY_SESSION_NOT_OBSERVED":1})
        self.assertIsNone(r["rows"][0]["entry_quote"])

    def test_missing_entry_and_later_gap(self):
        for i,status in ((1,"ENTRY_QUOTE_MISSING"),(2,"OBSERVED_PATH_GAP_REVIEW")):
            w,s,k=fixture()
            s[a.d.DATES[i]]["prices"]["twse","quote"].clear()
            r=a.inspect_window(w,s)
            self.assertEqual(r["counts"],{status:1})
            self.assertEqual(r["rows"][0]["observed_missing_quote_dates"],[a.d.DATES[i]])
            self.assertIsNone(r["net_return"])

    def test_action_quarantine_and_tpex_scope(self):
        w,s,k=fixture("tpex")
        s[a.d.DATES[2]]["affected"].add(k)
        r=a.inspect_window(w,s)
        self.assertEqual(r["counts"],{"OBSERVED_ACTION_REVIEW":1})
        s[a.d.DATES[2]]["affected"].clear()
        s[a.d.DATES[1]]["prices"]["tpex","full"][k]["open"]=99.
        r=a.inspect_window(w,s)
        self.assertEqual(r["counts"],{"ENTRY_QUOTE_MISSING":1})

    def test_registry_tamper_rejected(self):
        w,s,k=fixture()
        w["selected"][0]["rank"]=2
        with self.assertRaisesRegex(ValueError,"SELECTION_PIN"):a.inspect_window(w,s)
        w,s,k=fixture()
        w["endpoint_date_candidate"]=a.d.DATES[-1]
        with self.assertRaisesRegex(ValueError,"WINDOW_SCOPE"):a.inspect_window(w,s)

    def test_cost_arithmetic_and_monotonicity(self):
        vals=[a.scenario_net(100,100,b) for b in a.COSTS]
        self.assertTrue(vals[2]<vals[1]<vals[0]<0)
        self.assertAlmostEqual(float(vals[1]),(1-.0025)*(1-.001425-.003)/((1+.0025)*(1+.001425))-1,places=14)
        self.assertGreater(a.scenario_net(100,110,25),0)
        self.assertLess(a.scenario_net(100,90,25),0)

    def test_bad_cost_or_price_rejected(self):
        for o,c,b in ((0,100,25),(100,float("nan"),25),(100,100,0),(True,100,25),(100,100,True)):
            with self.assertRaises(ValueError):a.scenario_net(o,c,b)

if __name__=="__main__":unittest.main()
