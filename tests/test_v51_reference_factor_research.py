import unittest
from collections import Counter
from decimal import Decimal
from scripts.v51_reference_factor_research import Scenario,reference

class ReferenceScenario(unittest.TestCase):
    def test_explicit_prices_not_combined_dividend(self):
        self.assertEqual(reference({"除權息前收盤價":"100","除權息參考價":"97","權值+息值":"3"}),
                         (Decimal("100"),Decimal("97")))
        self.assertEqual(reference({"權值+息值":"3"}),(None,None))
    def test_reference_and_opening_basis_are_distinct(self):
        row={"除權息前收盤價":"100","除權息參考價":"97.123","開始交易基準價":"97.1"}
        diag=Counter()
        self.assertEqual(reference(row,diagnostics=diag),(Decimal("100"),Decimal("97.123")))
        self.assertEqual(diag["reference_and_opening_basis_differ"],1)
        del row["除權息參考價"]
        self.assertEqual(reference(row),(Decimal("100"),None))
    def test_numeric_alias_conflict_and_missing(self):
        row={"除權息前收盤價":"100","除權息前一日收盤價":"100.00",
             "除權息參考價":"97","除權參考價":"97.000"}
        self.assertEqual(reference(row),(Decimal("100"),Decimal("97")))
        row["除權參考價"]="96"
        self.assertEqual(reference(row),(Decimal("100"),None))
        row["除權參考價"]="--"
        self.assertEqual(reference(row),(Decimal("100"),None))
        row["除權參考價"]="97"
        row["除權息前一日收盤價"]="99"
        self.assertEqual(reference(row),(None,Decimal("97")))
    def test_conflicting_receipt_resets_even_with_valid_pair(self):
        dates=["2024-01-02","2024-01-03"]
        e=("twse","2330",dates[1],"CASH_DIVIDEND_CANDIDATE")
        acc=Scenario(dates,{e},{e:{(Decimal("100"),Decimal("97")),(Decimal("100"),None)}})
        for d,x in zip(dates,(1000000,970000)):
            acc.consume(["twse","2330",d,f"{x},{x},{x},{x},1000"])
        self.assertEqual(acc.transition["unresolved_event_reset"],1)
        self.assertEqual(acc.transition["reference_transition_applied"],0)
        self.assertEqual(len(acc.raw),1)
    def test_current_transition_and_unknown_reset(self):
        dates=["2024-01-02","2024-01-03","2024-01-04","2024-01-05"]
        a=("twse","2330",dates[1],"CASH_DIVIDEND_CANDIDATE")
        b=("twse","2330",dates[3],"CAPITAL_REDUCTION")
        acc=Scenario(dates,{a,b},{a:{(Decimal("100"),Decimal("95"))},b:{(Decimal("95"),Decimal("90"))}})
        for d,p in zip(dates,[100,95,95,90]):
            x=p*10000
            acc.consume(["twse","2330",d,f"{x},{x},{x},{x},1000"])
            if d==dates[1]:
                self.assertEqual(acc.raw[0]["close"],100)
                self.assertEqual(acc.adjusted[1]["close"],100)
        self.assertEqual(acc.transition["reference_transition_applied"],1)
        self.assertEqual(acc.transition["unresolved_event_reset"],1)
        self.assertEqual(len(acc.raw),1)
        self.assertEqual(acc.adjusted[0]["close"],90)
    def test_mismatch_and_gap_reset(self):
        dates=["2024-01-02","2024-01-03","2024-01-04"]
        e=("twse","2330",dates[2],"RIGHTS_CANDIDATE")
        for skip in (False,True):
            acc=Scenario(dates,{e},{e:{(Decimal("101"),Decimal("95"))}})
            for d in (dates[::2] if skip else dates):
                acc.consume(["twse","2330",d,"1000000,1000000,1000000,1000000,1000"])
            self.assertEqual(acc.transition["unresolved_event_reset"],1)
            self.assertEqual(len(acc.raw),1)
            self.assertEqual(acc.adjusted[0]["close"],100)
