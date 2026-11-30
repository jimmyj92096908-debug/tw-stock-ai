import unittest
from datetime import date
from decimal import Decimal
from scripts.v51_cash_gap_diagnostics import period_report,mismatch_report,magnitude

DAYS=["2025-01-02","2025-01-03","2025-01-06"]
def vals(cash):
    return tuple(map(Decimal,(cash,"100","98","0","0")))
def reader(cb):
    cb(("tpex","3105",DAYS[0],"1000000,1000000,1000000,1000000,1000"))
    cb(("tpex","3105",DAYS[1],"980000,980000,980000,980000,1000"))
    return {"rows_sha256":"test"}
class CashGap(unittest.TestCase):
    def test_magnitude_and_independent_price_check(self):
        c={("tpex","3105",DAYS[1],"CASH_DIVIDEND_CANDIDATE"):{vals("2.005")},
           ("tpex","3106",DAYS[1],"CASH_DIVIDEND_CANDIDATE"):{vals("1")},
           ("tpex","3107",DAYS[1],"CASH_DIVIDEND_CANDIDATE"):{vals("2")}}
        r=mismatch_report(c,DAYS,reader)
        self.assertEqual(r["mismatch_count"],2)
        x=r["mismatch_markets"]["tpex"]
        self.assertEqual(x["magnitude"],{"le_0.01":1,"le_1":1})
        self.assertEqual(x["direction"],{"reference_difference_below_cash":1,"reference_difference_above_cash":1})
        self.assertEqual(x["price_evidence"],{"prior_matches_and_event_bar_present":1,"missing_prior_or_event_bar":1})
        self.assertEqual(x["magnitude_with_matching_prior_and_event_bar"],{"le_0.01":1})
        self.assertEqual(r["strict_cash_proof"]["markets"]["tpex"]["no_prior_or_event_bar"],1)
    def test_requested_window_union_and_clean_priority(self):
        records=[("twse","ex",date(2025,1,2),date(2025,1,3),"no_parseable_table"),
                 ("twse","ex",date(2025,1,3),date(2025,1,3),"parsed_in_period")]
        r=period_report(DAYS,records)
        self.assertEqual(r["twse"]["ex"]["reference_session_counts"],
                         {"requested_but_not_cleanly_parsed":1,"parsed_in_period":1,"not_in_requested_window":1})
        self.assertEqual(r["tpex"]["ex"]["reference_session_counts"],{"not_in_requested_window":3})
    def test_thresholds_are_diagnostic_only(self):
        self.assertEqual(magnitude(Decimal("-0.0001")),"le_0.0001")
        self.assertEqual(magnitude(Decimal("0.0001001")),"le_0.001")
        self.assertEqual(magnitude(Decimal("5.01")),"gt_5")
