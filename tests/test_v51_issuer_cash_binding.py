import unittest
from decimal import Decimal as D
from types import SimpleNamespace
import numpy as np
from scripts.v51_issuer_cash_binding import PINS, validated_candidates, compare
from scripts.v51_twse_cash_priority import CASH_TYPE

class BindingTests(unittest.TestCase):
    def test_receipt_pins_and_roster(self):
        rows=[dict(stock_id=s,market="twse",ex_date="2023-07-04" if s=="2357" else "2023-06-30",
                   raw_sha256=h,receipt_content_consistency_verified=True,cash_ntd_per_share="5")
              for s,h in PINS.items()]
        r=dict(candidates=rows,errors={},http_request_attempts=0)
        self.assertEqual(len(validated_candidates(r)),3)
        with self.assertRaises(ValueError):
            validated_candidates({**r,"http_request_attempts":1})
        with self.assertRaises(ValueError):
            validated_candidates({**r,"candidates":[{**rows[0],"raw_sha256":"0"*64},*rows[1:]]})
    def test_compare_match_and_conflict(self):
        k=("twse","3416","2023-06-30",CASH_TYPE)
        c=SimpleNamespace(index={k[2]:1},bars={k[:2]:np.array([[100000,100000],[50000,50000]])})
        r=dict(cash_ntd_per_share="5",raw_sha256=PINS["3416"],stock_dividend_ntd="0")
        v={("息",D(5),D(10),D(5))}
        out=compare(k,r,v,c,{5:4,20:19})
        self.assertEqual(out["binding_status"],"issuer_exchange_and_price_arithmetic_match")
        self.assertFalse(out["new_cash_witness_approved"])
        self.assertEqual(compare(k,{**r,"cash_ntd_per_share":"4"},v,c,{5:4,20:19})["binding_status"],"issuer_exchange_amount_conflict")
    def test_mismatch_is_not_approval(self):
        k=("twse","3416","2023-06-30",CASH_TYPE)
        c=SimpleNamespace(index={},bars={})
        r=dict(cash_ntd_per_share="5",raw_sha256=PINS["3416"])
        out=compare(k,r,{("息",D(5),D(11),D(5))},c,{5:4,20:19})
        self.assertEqual(out["binding_status"],"issuer_amount_present_reference_or_bar_unresolved")
        self.assertEqual(out["reference_difference_diagnostic_only"],"6")
        self.assertFalse(out["new_cash_witness_approved"])
