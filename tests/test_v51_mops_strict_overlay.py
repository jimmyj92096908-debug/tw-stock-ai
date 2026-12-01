import unittest
from fractions import Fraction
from scripts.v51_mops_strict_overlay import accrual, selected_amount, single_holding_event, CASH_TYPE

def strict():
    return {"strict_dual_arithmetic_candidate":True,"amount_relation":"exact",
            "exchange_arithmetic_status":"exchange_component_arithmetic_match","exchange_type":"息",
            "new_cash_witness_approved":False,"mops_unresolved":None,"mops_reported_cash":"4.30",
            "exchange_reported_component":"4.3","exchange_prior_close":"100.5",
            "exchange_reference_price":"96.2","saved_prior_close":"100.5"}

class StrictOverlay(unittest.TestCase):
    def test_exact_fraction(self):
        self.assertEqual(accrual(1000000,960000,Fraction("4.3")),
                         (Fraction("-0.04"),Fraction("0.003"),Fraction("0.043")))
    def test_no_nonpositive_inputs(self):
        for args in ((0,100,1),(100,0,1),(100,100,0)):
            with self.assertRaises(ValueError):
                accrual(*args)
    def test_strict_gate(self):
        self.assertEqual(selected_amount(strict()),Fraction("4.3"))
        self.assertIsNone(selected_amount({"strict_dual_arithmetic_candidate":False}))
        for k,v in (("amount_relation","sub_micro_ntd_difference"),("mops_reported_cash","4.30000001"),
                    ("exchange_reference_price","96.1"),("saved_prior_close","100"),("new_cash_witness_approved",True)):
            with self.assertRaises(ValueError):
                selected_amount(dict(strict(),**{k:v}))
    def test_entry_exclusion_and_exit_inclusion(self):
        e=[("2023-06-30",CASH_TYPE)]
        self.assertIsNone(single_holding_event("twse","3045","2023-06-30","2023-07-05",e,[e[0][0]]))
        self.assertEqual(single_holding_event("twse","3045","2023-06-29","2023-06-30",e,[e[0][0]]),
                         ("twse","3045","2023-06-30",CASH_TYPE))
    def test_multiple_or_non_cash(self):
        for e in ([("2023-06-30",CASH_TYPE),("2023-07-03",CASH_TYPE)],[("2023-06-30","ex")],[]):
            self.assertIsNone(single_holding_event("twse","3045","2023-06-29","2023-07-05",e,[d for d,t in e]))
