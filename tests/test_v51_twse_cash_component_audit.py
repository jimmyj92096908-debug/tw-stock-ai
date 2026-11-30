import unittest
from decimal import Decimal
import numpy as np
from scripts.v51_paired_ridge_research import Cohorts
from scripts.v51_twse_cash_component_audit import Components,classify,CASH_TYPE

class ComponentAudit(unittest.TestCase):
    def setUp(self):
        self.c=Cohorts(["2025-01-02","2025-01-03"])
        self.c.bars["twse","2330"]=np.array([[1000000,1000000,100],[980000,980000,100]],dtype=np.int64)
        self.k=("twse","2330","2025-01-03",CASH_TYPE)
        self.row={"權/息":"息","權值+息值":"2","除權息前收盤價":"100","除權息參考價":"98"}
    def classify_row(self,row):
        a=Components()
        a.receive(self.k,row)
        return classify(self.k,a.rows[self.k],self.c)
    def test_reported_amount_only(self):
        self.assertEqual(self.classify_row(self.row),("exchange_component_arithmetic_match",Decimal(2)))
        del self.row["權值+息值"]
        self.assertEqual(self.classify_row(self.row),("no_reported_positive_component",None))
    def test_type_and_reference_guards(self):
        self.assertEqual(self.classify_row({**self.row,"權/息":"權息"})[0],"not_exact_pure_cash_type")
        self.assertEqual(self.classify_row({**self.row,"權值+息值":"3"})[0],"component_reference_mismatch")
        self.c.bars["twse","2330"][0,1]=990000
        self.assertEqual(self.classify_row(self.row)[0],"prior_close_mismatch")
    def test_conflicting_source_rows(self):
        a=Components()
        a.receive(self.k,self.row)
        a.receive(self.k,{**self.row,"權值+息值":"3"})
        self.assertEqual(classify(self.k,a.rows[self.k],self.c),("component_row_conflict",None))
