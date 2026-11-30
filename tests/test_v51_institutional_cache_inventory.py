import base64
import hashlib
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from scripts.v51_institutional_cache_inventory import filename_date,sample,run

class InventoryTest(unittest.TestCase):
    def test_dates(self):
        self.assertEqual(filename_date("twse-20250102.response.json"),"2025-01-02")
        self.assertEqual(filename_date("2025-01-02.json"),"2025-01-02")
        self.assertIsNone(filename_date("2025-02-30.json"))
        self.assertIsNone(filename_date("20250102-20250103.json"))
    def test_embedded_schema_and_no_values(self):
        with TemporaryDirectory() as tmp:
            root=Path(tmp)
            body=json.dumps({"fields":["stock_id","net"],"data":[["2330",42]]}).encode()
            p=root/"2025-01-02.json"
            p.write_text(json.dumps({"raw_base64":base64.b64encode(body).decode(),"raw_sha256":hashlib.sha256(body).hexdigest()}))
            r=sample(p,root)
            self.assertEqual(r["matching_hash_fields"],["raw_sha256"])
            self.assertEqual(r["embedded_schema"]["containers"]["data"]["first_array_width"],2)
            self.assertNotIn('"2330"',json.dumps(r))
    def test_inventory_counts_only_candidates(self):
        with TemporaryDirectory() as tmp:
            root=Path(tmp)
            f=root/"official-twse-institutional-cache";f.mkdir()
            for n in ("20250102.response.json","20250102.receipt.json","20250104.json","unknown.json"):
                (f/n).write_text("{}")
            r=run(root,["2025-01-02","2025-01-03"])
            a=r["markets"]["twse"]
            self.assertEqual(a["reference_dates_with_filename_candidates"],1)
            self.assertEqual(a["reference_dates_without_filename_candidates"],1)
            self.assertEqual(a["outside_reference_filename_dates"],1)
            self.assertEqual(a["undated_files"],1)
            self.assertTrue(r["filename_dates_not_source_date_proof"])
            self.assertEqual(r["markets"]["tpex"]["status"],"NOT_FOUND")
