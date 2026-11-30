import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
import numpy as np
from scripts.v51_fundamental_density_audit import Density,inspect_repair,FLAGS
from scripts.v51_integrated_ridge_research import FUND

class DensityAudit(unittest.TestCase):
    def test_density_and_structural_pe(self):
        cal=["2025-01-02","2025-01-03","2025-01-06"]
        d=Density(cal)
        row={"fundamental_provenance":dict.fromkeys(FLAGS,False),
             "fundamental_quality_status":dict.fromkeys(FUND,"OK")}
        row["fundamental_quality_status"]["pe_ratio_research_candidate"]="NONPOSITIVE_EPS"
        x=np.ones(9)
        x[4]=-1
        x[6]=np.nan
        d.consume(("twse","2330",cal[0]),row,x)
        d.consume(("twse","2330",cal[2]),row,x)
        r=d.report()["by_year"]["2025"]
        self.assertEqual(r["reference_sessions_without_panel"],1)
        self.assertEqual(r["max_signal_gap_sessions"],2)
        self.assertEqual(r["counts"]["earnings_yield_candidate_requires_price_proof"],2)
        self.assertEqual(r["counts"]["all_three_flags_true"],0)
        x[4]=1
        with self.assertRaisesRegex(ValueError,"NONPOSITIVE_EPS_INCONSISTENT"):
            d.consume(("twse","2330",cal[2]),row,x)
    def test_repair_schema_no_values_and_duplicate_rejection(self):
        with TemporaryDirectory() as tmp:
            root=Path(tmp)
            self.assertEqual(inspect_repair(root,"x.json")["status"],"NOT_FOUND")
            p=root/"x.json"
            p.write_text(json.dumps({"private_rows":[{"stock_id":"2330","value":12,"nested":{"foo":None}}]}))
            r=inspect_repair(root,"x.json")
            self.assertEqual(r["arrays"]["private_rows"]["fields"]["nested.foo"],{"NoneType":1})
            self.assertNotIn("2330",json.dumps(r))
            self.assertEqual(r["status"],"SCHEMA_INSPECTED_NOT_APPROVED")
            p.write_text('{"x":1,"x":2}')
            self.assertEqual(inspect_repair(root,"x.json")["status"],"SCHEMA_NOT_ACCEPTED")
