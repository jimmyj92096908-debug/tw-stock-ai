import json
import unittest
from datetime import date
from decimal import Decimal
from scripts.v51_expanded_cash_evidence import cash_rows,batches
from scripts.v51_action_history_pilot import inspect

class ExpandedCash(unittest.TestCase):
    def test_exact_economics_not_reference_inference(self):
        target=("twse","ex",date(2023,6,1),date(2023,6,30))
        obj={"stat":"OK","fields":["股票代號","資料日期","權/息","現金股利",
             "除權息前收盤價","除權息參考價","每仟股無償配股","現金增資股數"],
             "data":[["2330","112/06/05","息","3","100","97","0","0"],
                     ["2317","112/06/05","息","--","100","97","0","0"]]}
        raw=json.dumps(obj).encode()
        st,found,n,out=inspect(raw,*target)
        self.assertEqual(st,"parsed_nonempty")
        r=dict(cash_rows(raw,target,found))
        self.assertEqual(r[("twse","2330","2023-06-05","CASH_DIVIDEND_CANDIDATE")],
                         tuple(map(Decimal,("3","100","97","0","0"))))
        self.assertIsNone(r[("twse","2317","2023-06-05","CASH_DIVIDEND_CANDIDATE")][0])
        self.assertEqual(cash_rows(raw,target,[]),[])
        with self.assertRaises(ValueError):
            cash_rows(raw,target,[(("twse","2330","2023-06-06","CASH_DIVIDEND_CANDIDATE"),None,None)])
    def test_batch_inventory(self):
        b=batches()
        self.assertEqual(len(b),7)
        self.assertEqual(sum(len(t) for _,t,_,_ in b),152)
        self.assertEqual(len({name for name,_,_,_ in b}),7)
