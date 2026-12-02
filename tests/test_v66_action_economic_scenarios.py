from fractions import Fraction as F
import unittest
from scripts.v66_action_economic_scenarios import TERMS, value, reference, payment_state

class ActionEconomics(unittest.TestCase):
    def test_split_neutral(self):
        self.assertEqual(value(F(100),F(10),F(10),F(0)),0)
    def test_cash_reduction_neutral(self):
        self.assertEqual(value(F(28),F(35),F(".7"),F("3.5")),0)
    def test_loss_reduction_neutral(self):
        self.assertEqual(value(F(4),F(16),F(".25"),F(0)),0)
    def test_gross_entitlement_gain(self):
        self.assertEqual(value(F(100),F(12),F(10),F(0)),F(".2"))
    def test_invalid_values(self):
        for args in [(0,1,1,0),(1,0,1,0),(1,1,0,0),(1,1,1,-1)]:
            with self.assertRaisesRegex(ValueError,"ECONOMICS"):
                value(*map(F,args))
    def test_reference_parity(self):
        self.assertTrue(reference(F("28.65"),F("36.64"),F(".7"),F(3)))
        self.assertFalse(reference(F("28.65"),F("36.65"),F(".7"),F(3)))
    def test_four_frozen_reference_rows(self):
        for s,old,published in (("3290","28.65","36.64"),
                               ("2101","40","44.08"),
                               ("4414","3.17","12.03"),
                               ("9927","52.4","69.11")):
            with self.subTest(stock=s):
                ratio,cash=map(F,TERMS[s][3:5])
                self.assertTrue(reference(F(old),F(published),ratio,cash))
                self.assertFalse(reference(F(old),F(published)+F(".01"),ratio,cash))
                self.assertFalse(reference(F(old),F(published)-F(".01"),ratio,cash))
    def test_reference_exact_cent_boundary(self):
        self.assertTrue(reference(F("10.01"),F("10.01"),F(1),F(0)))
        self.assertFalse(reference(F("10.01"),F("10"),F(1),F(0)))
    def test_reference_invalid_input(self):
        for args in [(3,1,1,3),(3,1,0,0),(3,0,1,0),(3,1,1,-1)]:
            with self.assertRaisesRegex(ValueError,"REFERENCE_INPUT"):
                reference(*map(F,args))
    def test_reference_exact_cash_ratio(self):
        for s in ("3290","2101","9927"):
            r,c=map(F,TERMS[s][3:5])
            self.assertEqual(10*r+c,10)
    def test_receivable_after_exit(self):
        self.assertEqual(payment_state(F(3),"2025-08-29","2025-08-28"),
                         "SCHEDULED_AFTER_EXIT_RECEIVABLE_ONLY")
    def test_payment_same_day(self):
        self.assertEqual(payment_state(F(3),"2025-08-29","2025-08-29"),
                         "SCHEDULED_ON_EXIT_RECEIPT_TIME_UNVERIFIED")
    def test_payment_before_exit(self):
        self.assertEqual(payment_state(F(3),"2025-08-29","2025-09-01"),
                         "SCHEDULED_BEFORE_EXIT_RECEIPT_UNVERIFIED")
    def test_no_cash(self):
        self.assertEqual(payment_state(F(0),None,"2025-09-01"),"NO_GENERAL_CASH_REFUND")
    def test_missing_payment(self):
        self.assertEqual(payment_state(F(3),None,"2025-09-01"),"PAYMENT_SCHEDULE_UNKNOWN")

if __name__=="__main__":
    unittest.main()
