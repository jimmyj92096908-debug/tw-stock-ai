import unittest
from datetime import date
from unittest.mock import patch
from scripts import v108_corporate_action_gap_inventory as v

CAL=["2024-01-02","2024-01-03","2024-02-01"]
A=("twse","2330","2024-01-03","CASH_DIVIDEND_CANDIDATE")
B=("twse","2331","2024-01-03","CAPITAL_REDUCTION")
C=("tpex","3362","2024-01-03","RIGHTS_CANDIDATE")

def period(m,k,a,b,st):
    return m,k,date.fromisoformat(a),date.fromisoformat(b),st

class Inventory(unittest.TestCase):
    def test_gap_precedence(self):
        records=[period("twse","reduction",CAL[0],CAL[2],"unverified"),
                 period("twse","reduction",CAL[1],CAL[1],"parsed_in_period")]
        rows,months=v.gap_inventory(CAL,records)
        x=[r for r in rows if (r["market"],r["kind"])==("twse","reduction")]
        self.assertEqual([r["date"] for r in x],[CAL[0],CAL[2]])
        self.assertTrue(all(r["status"]=="REQUESTED_NOT_CLEANLY_PARSED" for r in x))
        self.assertEqual(len([r for r in months if r["kind"]=="reduction" and r["market"]=="twse"]),2)
    def test_no_requested_window(self):
        rows,months=v.gap_inventory(CAL,[])
        self.assertEqual(len(rows),12)
        self.assertTrue(all(r["status"]=="NOT_REQUESTED" and r["receipt_statuses"]==[] for r in rows))
        self.assertEqual(sum(r["gap_reference_sessions"] for r in months),12)
    def test_bad_calendar(self):
        with self.assertRaisesRegex(ValueError,"CALENDAR"):
            v.gap_inventory(CAL+CAL,[])
    def test_numeric_missing_and_text(self):
        i=v.FieldInventory([A,B])
        i.add(A,{"現金股利":"2.50","除權息前收盤價":"--","除權息參考價":"未定","每仟股無償配股":"0"})
        r=i.result()["by_market_type"]
        a=r["twse/CASH_DIVIDEND_CANDIDATE"]
        self.assertEqual(a["cash/NUMERIC_CANDIDATE"],1)
        self.assertEqual(a["prior_close/MISSING"],1)
        self.assertEqual(a["reference_price/OTHER_TEXT"],1)
        self.assertEqual(a["bonus_shares/NUMERIC_CANDIDATE"],1)
        self.assertEqual(r["twse/CAPITAL_REDUCTION"]["no_callback_row"],1)
    def test_raw_variants_not_normalized(self):
        i=v.FieldInventory([A])
        i.add(A,{"現金股利":"2.50"});i.add(A,{"現金股利":"2.5"})
        r=i.result()["by_market_type"]["twse/CASH_DIVIDEND_CANDIDATE"]
        self.assertEqual(r["cash/FIELD_VARIANTS"],1)
        self.assertEqual(r["multiple_field_vectors"],1)
        self.assertEqual(r["with_callback_row"],1)
    def test_duplicate_callback(self):
        i=v.FieldInventory([A])
        for _ in range(2):i.add(A,{"現金股利":"2.5"})
        r=i.result()
        self.assertEqual(r["by_market_type"]["twse/CASH_DIVIDEND_CANDIDATE"]["multiple_field_vectors"],0)
        self.assertEqual(r["callback_schema_counts"]["twse/CASH_DIVIDEND_CANDIDATE"]["現金股利"],2)
    def test_ambiguous_alias(self):
        i=v.FieldInventory([A])
        i.add(A,{"現金股利":"2","每股現金股利":"3"})
        r=i.result()
        self.assertEqual(r["by_market_type"]["twse/CASH_DIVIDEND_CANDIDATE"]["cash/AMBIGUOUS_ALIAS"],1)
        self.assertEqual(r["ambiguous_alias_counts"]["twse/CASH_DIVIDEND_CANDIDATE/cash"],1)
    def test_outside_union_not_admitted(self):
        i=v.FieldInventory([A]);i.add(C,{"每仟股無償配股":"100"})
        r=i.result()
        self.assertEqual(r["callback_outside_frozen_union"]["tpex/RIGHTS_CANDIDATE"],1)
        self.assertEqual(set(r["by_market_type"]),{"twse/CASH_DIVIDEND_CANDIDATE"})
    def test_parent_tamper(self):
        with patch.object(v.p,"read_bounded",return_value=b"{}"),self.assertRaisesRegex(ValueError,"V107H_PARENT_SHA"):
            v.parent_gate(None)

if __name__=="__main__":unittest.main()
