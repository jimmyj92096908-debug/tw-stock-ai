import unittest
from datetime import date,timedelta
from decimal import Decimal
import numpy as np
from scripts.v51_twse_cash_priority import Priority,gap,CASH_TYPE
from scripts.v51_paired_ridge_research import Cohorts,HORIZONS
from scripts.v51_integrated_ridge_research import label

class CashPriority(unittest.TestCase):
    def setUp(self):
        self.cal=[(date(2025,1,1)+timedelta(days=i)).isoformat() for i in range(40)]
        self.c=Cohorts(self.cal)
        self.c.bars["twse","2330"]=np.tile(np.array([1000000,1000000,100],dtype=np.int64),(40,1))
    def receive(self,a,i):
        a.receive("twse","2330",self.cal[i],self.cal[i-1],np.zeros(15),
                  tuple(label(self.c.bars["twse","2330"],i,h) for h in HORIZONS))
    def test_single_cash_vs_multiple(self):
        k=("twse","2330",self.cal[12],CASH_TYPE)
        a=Priority(self.c,[k,("twse","2330",self.cal[17],"RIGHTS")],[],
                   {k:{(None,Decimal(100),Decimal(98),None,None)}})
        self.receive(a,10)
        self.assertEqual(a.targets[k][5],1)
        self.assertEqual(a.targets[k][20],0)
        self.assertEqual(a.reasons[5]["missing_explicit_positive_cash"],1)
        self.assertEqual(a.reasons[20]["multiple_observed_events"],1)
        self.receive(a,11)
        self.assertEqual(a.targets[k][5],1)
    def test_gap_types(self):
        self.assertEqual(gap(None),"no_economic_row")
        self.assertEqual(gap({(None,100,98,0,0)}),"missing_explicit_positive_cash")
        self.assertEqual(gap({(2,100,98,None,0)}),"zero_share_components_unverified")
        self.assertEqual(gap({(2,100,97,0,0)}),"reference_arithmetic_mismatch")
    def test_strict_cash_not_target(self):
        k=("twse","2330",self.cal[12],CASH_TYPE)
        a=Priority(self.c,[k],[("twse","2330",self.cal[12],"2","100","98")],{})
        self.receive(a,10)
        self.assertFalse(a.targets)
        self.assertFalse(a.reasons)
