import unittest
from unittest.mock import patch
from pathlib import Path
from scripts import v108_price_basis_witness as v

CAL=["2024-01-02","2024-01-03","2024-01-04","2024-01-05","2024-01-08"]
IDX={d:i for i,d in enumerate(CAL)}
E=("tpex","1240",CAL[2],"CASH_DIVIDEND_CANDIDATE")
R=("tpex","1799",CAL[4],"CAPITAL_REDUCTION")

def ex(**kw):
    return {"status":"SIMPLE_EX_CANDIDATE","prior_close_candidate":"50",
        "reference_price_candidate":"48","cash_per_old_share":"2",
        "share_multiplier_candidate":"1","reference_value_residual_per_old_share":"0",**kw}

def reduction(**kw):
    return {"status":"SIMPLE_REDUCTION_CANDIDATE","prior_close_candidate":"10.50",
        "reference_price_candidate":"15","cash_per_old_share":"0","share_multiplier_candidate":".7",
        "stop_date_candidate":CAL[1],"reference_value_residual_per_old_share":"0",**kw}

def red(**kw):
    return reduction(**{"share_multiplier_candidate":"0.7",**kw})

def row(ident,x):
    return {"identity":ident,"status":x["status"],"variants":[{"candidate":x}]}

class PriceBasis(unittest.TestCase):
    def test_exact_cash(self):
        self.assertEqual(v.economics(ex())[0],"EXACT_REFERENCE_ARITHMETIC")
    def test_half_cent_not_exact(self):
        self.assertEqual(v.economics(ex(reference_price_candidate="48.005",
            reference_value_residual_per_old_share="0.005"))[0],"WITHIN_HALF_CENT_REFERENCE_SENSITIVITY")
        self.assertEqual(v.economics(ex(reference_price_candidate="48.01",
            reference_value_residual_per_old_share="0.01"))[0],"REFERENCE_ARITHMETIC_DIFFERS")
    def test_invalid_numbers(self):
        for val in (None,"-1","NaN","1e2",True):
            self.assertEqual(v.economics(ex(cash_per_old_share=val))[0],"MISSING_NUMERIC")
        self.assertEqual(v.economics(ex(cash_per_old_share="50"))[0],"INVALID_SIMPLE_ECONOMICS")
    def test_zero_economics_and_bad_ratio(self):
        self.assertEqual(v.economics(ex(cash_per_old_share="0"))[0],"INVALID_SIMPLE_ECONOMICS")
        self.assertEqual(v.economics(red(share_multiplier_candidate="1.1"))[0],"INVALID_SIMPLE_ECONOMICS")
    def test_residual_parity(self):
        with self.assertRaisesRegex(ValueError,"RESIDUAL_PARITY"):
            v.economics(ex(reference_value_residual_per_old_share="1"))
    def test_ex_bridge(self):
        status,x=v.witness(CAL,IDX,E,ex(),{CAL[1]:500000,CAL[2]:480000},set())
        self.assertEqual(status,"BRIDGE_PRIOR_CLOSE_MATCH")
        self.assertEqual(x["raw_close_change"],v.D("-.04"))
        self.assertEqual(x["reference_relative_close_change"],0)
        self.assertEqual(x["theoretical_holding_value_change"],0)
    def test_reduction_bridge(self):
        status,x=v.witness(CAL,IDX,R,red(),{CAL[0]:105000,CAL[4]:150000},set())
        self.assertEqual(status,"BRIDGE_PRIOR_CLOSE_MATCH")
        self.assertGreater(x["raw_close_change"],v.D(".42"))
        self.assertEqual(x["theoretical_holding_value_change"],0)
    def test_stop_bar_and_boundary(self):
        bars={CAL[0]:105000,CAL[2]:105000,CAL[4]:150000}
        self.assertEqual(v.witness(CAL,IDX,R,red(),bars,set())[0],"BAR_DURING_SCHEDULED_STOP")
        self.assertEqual(v.witness(CAL,IDX,R,red(stop_date_candidate=CAL[0]),bars,set())[0],"STOP_BOUNDARY_UNVERIFIED")
    def test_missing_and_mismatch(self):
        self.assertEqual(v.witness(CAL,IDX,E,ex(),{},set())[0],"MISSING_BRIDGE_BAR")
        self.assertEqual(v.witness(CAL,IDX,E,ex(),{CAL[1]:490000,CAL[2]:480000},set())[0],"PRIOR_CLOSE_MISMATCH")
    def test_other_action(self):
        self.assertEqual(v.witness(CAL,IDX,R,red(),{CAL[0]:105000,CAL[4]:150000},{CAL[2]})[0],
            "OTHER_OBSERVED_ACTION_IN_BRIDGE")
    def test_same_date_and_unmatched(self):
        s=v.Study(CAL,[row(E,ex()),row((*E[:3],"RIGHTS_CANDIDATE"),{"status":"OTHER"}),row(R,red())])
        s.issuer(E[:2],{CAL[1]:500000,CAL[2]:480000})
        x=s.result()
        self.assertEqual(x["tpex/CASH_DIVIDEND_CANDIDATE"]["counts"]["bridge/SAME_DATE_ACTION_COLLISION"],1)
        self.assertEqual(x["tpex/CAPITAL_REDUCTION"]["counts"]["bridge/ISSUER_NOT_IN_SNAPSHOT"],1)
        self.assertEqual(x,s.result())
    def test_joint_counts(self):
        s=v.Study(CAL,[row(E,ex())])
        s.issuer(E[:2],{CAL[1]:500000,CAL[2]:480000})
        x=s.result()["tpex/CASH_DIVIDEND_CANDIDATE"]
        self.assertEqual(x["counts"]["joint/EXACT_REFERENCE_ARITHMETIC"],1)
        self.assertEqual(v.D(x["mean_bridge_diagnostics"]["theoretical_holding_value_change"]),0)
        with self.assertRaisesRegex(ValueError,"DUPLICATE_ISSUER"):s.issuer(E[:2],{})
    def test_pinned_digest_format(self):
        for value in (v.PARENT_SHA,v.PIN,v.SNAPSHOT_HASH):
            self.assertRegex(value,r"^[0-9a-f]{64}$")
        self.assertEqual(v.PARENT_SHA,"4ce01734431b5779bddd66f96845274e364f6dbc2a5f753e64908dd90cd1d2f2")
    def test_parent_tamper(self):
        with patch.object(v.p,"read_bounded",return_value=b"{}"),self.assertRaisesRegex(ValueError,"PARENT_SHA"):
            v.parent_gate(Path("."))

if __name__=="__main__":unittest.main()
