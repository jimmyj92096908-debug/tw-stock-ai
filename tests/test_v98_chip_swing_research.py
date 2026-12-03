import unittest
from scripts import v98_chip_swing_research as v

CAL=["2024-01-02","2024-01-03","2024-01-04","2024-01-05"]
def row(prior=False,**kw):
    return dict(zip(v.FIELDS,[".05",".03","0","-.02","0","0"]))|{"market":"twse","stock_id":"2330",
        "signal_date":CAL[1 if prior else 2],"source_date":CAL[0 if prior else 1]}|kw
def analyze(c,p=None):
    return v.analyze(CAL,CAL[2],"twse","2330",c,p)

class ChipSwing(unittest.TestCase):
    def test_support(self):
        r=analyze(row())
        self.assertEqual(r["status"],"CHIP_SUPPORT_CANDIDATE")
        self.assertTrue(r["flags"]["positive_flow_nonincreasing_margin"])
    def test_reversal(self):
        p=row(True,foreign_net20_over_volume20_lag1="-.05",trust_net20_over_volume20_lag1="-.03")
        self.assertTrue(analyze(row(),p)["flags"]["joint_negative_to_positive20"])
    def test_weakening(self):
        c=row(foreign_net20_over_volume20_lag1="-.05",trust_net20_over_volume20_lag1="-.03")
        r=analyze(c,row(True))
        self.assertTrue(r["flags"]["joint_positive_to_negative20"])
        self.assertEqual(r["status"],"CHIP_RISK_WARNING")
    def test_margin_surge_with_selling(self):
        c=row(foreign_net20_over_volume20_lag1="-.01",trust_net20_over_volume20_lag1="-.01",margin_balance_change_over_previous=".10")
        self.assertIn("selling_with_margin_surge",analyze(c)["warnings"])
    def test_short_lending_independent(self):
        r=analyze(row(sbl_sale_balance_daily_change=".10",short_balance_change_over_previous=".11"))
        self.assertEqual(r["warnings"],["lending_balance_surge","margin_short_balance_surge"])
    def test_missing_not_zero(self):
        r=analyze(row(margin_balance_change_over_previous=None))
        self.assertIsNone(r["flags"]["margin_balance_surge"])
        self.assertIsNone(r["flags"]["positive_flow_nonincreasing_margin"])
        self.assertIsNone(r["flags"]["joint_negative_to_positive20"])
        self.assertEqual(r["status"],"INSUFFICIENT_CORE_CHIP_EVIDENCE")
    def test_warning_survives_missing(self):
        r=analyze(row(margin_balance_change_over_previous=None,sbl_sale_balance_daily_change=".20"))
        self.assertEqual(r["status"],"CHIP_RISK_WARNING")
        self.assertIn("margin_balance_change_over_previous",r["missing_core_fields"])
    def test_absent_current(self):
        r=analyze(None)
        self.assertEqual(len(r["missing_core_fields"]),6)
        self.assertTrue(all(x is None for x in r["flags"].values()))
    def test_wrong_identity_or_lag(self):
        for kw in ({"market":"tpex"},{"stock_id":"2317"},{"source_date":CAL[0]},
                   {"source_date":CAL[2]},{"signal_date":CAL[3]}):
            with self.assertRaisesRegex(ValueError,"OBSERVATION"):
                analyze(row(**kw))
        with self.assertRaisesRegex(ValueError,"OBSERVATION"):
            analyze(row(),row())
    def test_invalid_numeric(self):
        for x in (True,"NaN","Infinity","-1.01"):
            with self.assertRaisesRegex(ValueError,"FACTOR"):
                analyze(row(margin_balance_change_over_previous=x))
    def test_calendar_and_scope(self):
        with self.assertRaisesRegex(ValueError,"CALENDAR"):
            v.analyze(CAL[::-1],CAL[2],"twse","2330",None)
        with self.assertRaisesRegex(ValueError,"STOCK_SCOPE"):
            v.analyze(CAL,CAL[2],"twse","1589",None)
        with self.assertRaisesRegex(ValueError,"LAG_HISTORY"):
            v.analyze(CAL,CAL[0],"twse","2330",None)
    def test_no_false_certification(self):
        r=analyze(row(),row(True))
        self.assertFalse(r["full_chip_dimension_complete"])
        self.assertIsNone(r["daytrade_ratio"])
        self.assertIsNone(r["tdcc_ownership_change"])
        self.assertFalse(r["historical_availability_verified"])
        self.assertFalse(r["source_authentication_verified"])
        self.assertFalse(r["trade_authorized"])
        self.assertEqual(r["model_release"],"BLOCKED")

if __name__=="__main__":
    unittest.main()
