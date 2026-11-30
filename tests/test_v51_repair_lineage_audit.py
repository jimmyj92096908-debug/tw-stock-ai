import unittest
import numpy as np
from scripts.v51_repair_lineage_audit import Lineage,digest,fingerprints

class RepairLineage(unittest.TestCase):
    def fixture(self):
        panel={"fundamental_provenance":{"financial_quarter":"2025Q3"}}
        row={"market":"twse","stock_id":"2330","signal_date":"2025-11-28",
             "financial_quarter":"2025Q3","target_row_sha256":digest(panel),
             "numeric_value":12.,"research_only":True,"approved_for_training":False,
             "approved_for_live_use":False,"trade_authorized":False,
             "accounting_equivalence_verified":False,"historical_publication_verified":False,
             "historical_vintage_verified":False,"income_period_basis_verified":False}
        return panel,row
    def test_missing_same_period_and_hash(self):
        panel,r=self.fixture()
        l=Lineage([r],[])
        x=np.ones(9);x[8]=np.nan
        l.consume(("twse","2330","2025-11-28"),panel,x)
        self.assertEqual(l.report()["counts"]["candidate_identity_quarter_missing_hash_match"],1)
        self.assertTrue(np.isnan(x[8]))
    def test_conflict_and_duplicate(self):
        panel,r=self.fixture()
        with self.assertRaises(ValueError):
            Lineage([r],[r])
        l=Lineage([r],[])
        panel["fundamental_provenance"]["financial_quarter"]="2025Q2"
        l.consume(("twse","2330","2025-11-28"),panel,np.ones(9))
        c=l.report()["counts"]
        self.assertEqual(c["candidate_quarter_mismatch"],1)
        self.assertNotIn("candidate_identity_quarter_missing_hash_match",c)
    def test_encoding_and_unmatched(self):
        self.assertNotEqual(fingerprints({"a":"中"})["ascii_compact"],fingerprints({"a":"中"})["utf8_compact"])
        _,r=self.fixture()
        self.assertEqual(Lineage([r],[]).report()["counts"]["candidate_identity_unmatched"],1)
