import unittest
from datetime import datetime,timezone
from decimal import Decimal
from scripts import v51_tdcc_probe as t

class TDCCProbe(unittest.TestCase):
    def fixture(self):
        r={i:(0,0,Decimal(0)) for i in range(1,16)}
        r[1]=(100,10000,Decimal("0.5"))
        r[15]=(1,1990000,Decimal("99.5"))
        r[17]=(101,2000000,Decimal(100))
        return r

    def test_ratios(self):
        r=t.calculate(self.fixture())
        self.assertEqual(r["big_pct"],"99.500000")
        self.assertEqual(r["mega_pct"],r["big_pct"])
        self.assertEqual(r["small_pct"],"0.500000")

    def test_adjustment_and_conservation(self):
        r=self.fixture();r[16]=(None,100,None)
        with self.assertRaisesRegex(ValueError,"TDCC_NONZERO_ADJUSTMENT_REVIEW"):
            t.calculate(r)
        r=self.fixture();r[17]=(102,2000000,Decimal(100))
        with self.assertRaisesRegex(ValueError,"TDCC_TOTAL_RECONCILIATION"):
            t.calculate(r)

    def test_incomplete_and_wrong_tier(self):
        r=self.fixture();del r[2]
        with self.assertRaisesRegex(ValueError,"TDCC_INCOMPLETE_LEVELS"):
            t.calculate(r)
        r=self.fixture();r[1]=(1,10000,Decimal(".5"))
        with self.assertRaisesRegex(ValueError,"TDCC_TIER_BOUNDS"):
            t.calculate(r)

    def test_parse_scope_duplicate(self):
        raw=",".join(t.FIELDS)+"\n"+"".join(f"20261127,2330,{i},{n},{s},{p}\n" for i,(n,s,p) in self.fixture().items())
        stamp=datetime(2026,12,2,tzinfo=timezone.utc)
        roster={"2330":"twse","6488":"tpex"}
        r=t.parse(raw.encode(),roster,stamp)
        self.assertEqual(r["matched_verified_rows"],1)
        self.assertEqual(r["blocked_counts"],{"MISSING_STOCK":1})
        r=t.parse((raw+"20261127,2330,1,100,10000,0.5\n").encode(),roster,stamp)
        self.assertEqual(r["matched_verified_rows"],0)

    def test_change_guard(self):
        a={"stock_id":"2330","market":"twse","as_of_date":"2026-11-20",**t.calculate(self.fixture())}
        b={**a,"as_of_date":"2026-11-27"}
        self.assertEqual(t.change(a,b,1)["big_pct_delta_pp"],"0.000000")
        self.assertEqual(t.change(a,b,4)["status"],"MISSING_EXACT_WEEK_ENDPOINT")
        b["total_shares"]+=1
        self.assertEqual(t.change(a,b,1)["status"],"TDCC_DENOMINATOR_CHANGED_REVIEW")
