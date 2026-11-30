import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from scripts.v51_repair_payload_schema import inspect

class RepairPayload(unittest.TestCase):
    def test_inner_schema_and_no_values(self):
        with TemporaryDirectory() as t:
            root=Path(t)
            p=root/"repair.json"
            payload={"approved_for_training":False,"private_rows":[{"stock_id":"2330","roe":1.2}]}
            p.write_text(json.dumps({"payload":payload,"payload_sha256":"unverified"}))
            r=inspect(root,"repair.json")
            self.assertEqual(r["payload_schema"]["arrays"]["private_rows"]["rows"],1)
            self.assertNotIn("2330",json.dumps(r))
            self.assertTrue(r["embedded_payload_digest_not_verified"])
            payload["approved_for_training"]=True
            p.write_text(json.dumps({"payload":payload}))
            with self.assertRaisesRegex(ValueError,"UNEXPECTED_APPROVAL"):
                inspect(root,"repair.json")
