import unittest
from datetime import date,timedelta
import numpy as np
from scripts.v51_expanded_chip_label_audit import Audit,CASH_TYPE
from scripts.v51_paired_ridge_research import Cohorts,HORIZONS
from scripts.v51_integrated_ridge_research import label

class LabelAudit(unittest.TestCase):
    def setUp(self):
        self.cal=[(date(2025,1,1)+timedelta(days=i)).isoformat() for i in range(40)]
        self.c=Cohorts(self.cal)
        self.c.bars["twse","2330"]=np.tile(np.array([1000000,1000000,100],dtype=np.int64),(40,1))
    def receive(self,a,i):
        a.receive("twse","2330",self.cal[i],self.cal[i-1],np.zeros(15),
                  tuple(label(self.c.bars["twse","2330"],i,h) for h in HORIZONS))
    def test_cash_entry_and_unresolved(self):
        d=self.cal[12]
        a=Audit(self.c,[("twse","2330",d,CASH_TYPE),("twse","2330",self.cal[17],"RIGHTS")],
                [("twse","2330",d,"2","100","98")])
        self.receive(a,10)
        self.assertEqual(a.buckets["twse",5]["strict_cash_scenario"],1)
        self.assertEqual(a.delta["twse",5],20000)
        self.assertEqual(a.buckets["twse",20]["unresolved_holding_event"],1)
        self.receive(a,11)
        self.assertEqual(a.buckets["twse",5]["entry_day_event_excluded"],1)
    def test_missing_and_censored(self):
        a=Audit(self.c,[],[])
        self.c.bars["twse","2330"][12,2]=0
        self.receive(a,10)
        self.assertEqual(a.buckets["twse",5]["missing_price_or_volume_path"],1)
        self.receive(a,38)
        self.assertEqual(a.buckets["twse",20]["right_censored"],1)
    def test_no_event_not_approval_and_wrong_label(self):
        a=Audit(self.c,[],[])
        self.receive(a,10)
        self.assertEqual(a.buckets["twse",5]["no_observed_event"],1)
        with self.assertRaises(ValueError):
            a.receive("twse","2330",self.cal[11],self.cal[10],np.zeros(15),(1.,0.))
