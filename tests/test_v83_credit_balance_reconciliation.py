import unittest
from scripts.v83_credit_balance_reconciliation import reconcile,components,review,audit_market,TP_KEYS
from scripts.v80_credit_source_candidates import candidate
from tests.test_v80_credit_source_candidates import twbody,twrow,tpbody,tprow

def tpex_row():
    r=tprow()
    r.update(dict(zip(TP_KEYS,("90","12","2","0","100","8","5","2","1","10","0"))))
    return r

class CreditReconciliation(unittest.TestCase):
    def test_direct(self):
        self.assertEqual(reconcile(100,20,5,1,114,3),"DIRECT_MATCH")
    def test_offset(self):
        self.assertEqual(reconcile(100,20,5,1,111,3),"OFFSET_SUBTRACTED_MATCH")
    def test_zero_offset(self):
        self.assertEqual(reconcile(100,20,5,1,114,0),"BOTH_MATCH_ZERO_OFFSET")
    def test_missing(self):
        self.assertEqual(reconcile(None,20,5,1,114,0),"MISSING_COMPONENT")
        self.assertEqual(reconcile(100,20,5,1,114,None),"DIRECT_MATCH")
    def test_unreconciled(self):
        self.assertEqual(reconcile(100,20,5,1,109,3),"UNRECONCILED")
    def test_tpex_component_direction(self):
        self.assertEqual(components("tpex",tpex_row()),[90,12,2,0,100,8,5,2,1,10,0])
    def test_tpex_changes(self):
        old=candidate("tpex","8937",100,10,200,50)
        out=review("tpex","8937",tpex_row(),old)
        self.assertEqual(out["values"],["0.50000000","0.20000000","0.10000000","0.11111111","0.25000000"])
    def test_no_fabricated_change(self):
        row=tpex_row()
        row["MarginPurchase"]="999"
        row["ShortSaleBalancePreviousDay"]="0"
        old=candidate("tpex","8937",100,10,200,50)
        out=review("tpex","8937",row,old)
        self.assertEqual(out["values"][3:],[None,None])
        self.assertEqual(out["margin_arithmetic"],"UNRECONCILED")
    def test_missing_schema_fails(self):
        row=tpex_row()
        del row["MarginPurchaseBalancePreviousDay"]
        with self.assertRaisesRegex(ValueError,"TPEX_PREVIOUS_SCHEMA"):
            components("tpex",row)
    def test_old_parity(self):
        with self.assertRaisesRegex(ValueError,"OLD_BALANCE_PARITY"):
            review("tpex","8937",tpex_row(),candidate("tpex","8937",101,10,200,50))
    def test_twse_previous_parity(self):
        old=candidate("twse","2330",110,20,200,100,100,25)
        rec=review("twse","2330",twrow(),old)
        self.assertEqual(rec["values"],old["values"])
    def test_full_tpex_audit(self):
        rows,meta=audit_market("tpex",tpbody([tpex_row()]),{"8937":"tpex","3290":"tpex"})
        self.assertEqual(len(rows),1)
        self.assertEqual(meta["matched_source_rows"],1)
        self.assertEqual(meta["missing_source_rows"],1)
        self.assertEqual(meta["factor_numeric_counts"]["margin_balance_change_over_previous"],1)
    def test_full_twse_audit(self):
        rows,meta=audit_market("twse",twbody(),{"2330":"twse","2317":"twse"})
        self.assertEqual(len(rows),1)
        self.assertEqual(meta["candidate_rows"],1)
        self.assertEqual(meta["missing_source_rows"],1)

if __name__=="__main__":
    unittest.main()
