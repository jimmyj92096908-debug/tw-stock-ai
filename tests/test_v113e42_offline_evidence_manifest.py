import hashlib
from pathlib import Path
import tempfile
import unittest
from datetime import timezone
from scripts import v113e42_offline_evidence_manifest as a

DETAIL="Status: Granted.\nHash Algorithm: sha256\nTime stamp: Dec  5 04:04:17 2026 GMT\n"

def fixture():
    r={"status":"V113E41_SIGNED_TIMESTAMP_CHECK_COMPLETE",
       "commitment_sha256":a.PINS["commitment"],"receipt_sha256":a.PINS["commitment.tsr"],
       "query_sha256":a.PINS["commitment.tsq"],"root_sha256":a.PINS["root.der"],
       "intermediate_sha256":a.PINS["intermediate.pem"],"signed_timestamp_utc":a.SIGNED.isoformat(),
       "deadline":a.DEADLINE.isoformat(),"selected_paths":566,"model_release":"BLOCKED",
       **{k:True for k in ("signature_verified","query_verified","digest_verified","before_deadline",
           "original_receipt_reused","original_receipt_unchanged")},
       **{k:False for k in ("certificate_revocation_verified","prospective_protocol_activated",
           "profitability_verified","trade_authorized")}}
    c={"status":"V113E3_LOCAL_PREENTRY_COMMITMENT_CANDIDATE","selected_paths":566,"window_count":4,
       "signal_generation_kind":"HISTORICAL_RECONSTRUCTION","primary_stride_windows":0,
       "historical_primary_arm_unchanged":True,"no_retroactive_signal_claim":True,
       "prospective_protocol_activated":False,"trade_authorized":False,"model_release":"BLOCKED"}
    return r,c

class EvidenceManifest(unittest.TestCase):
    def test_exact_signed_time(self):
        self.assertEqual(a.parse_signed_time(DETAIL),a.SIGNED)
    def test_wrong_status_hash_or_duplicate_time(self):
        for detail in (DETAIL.replace("Granted.","Rejected."),
                       DETAIL.replace("sha256","sha1"),
                       DETAIL+"Time stamp: Dec  5 04:04:17 2026 GMT\n"):
            with self.assertRaisesRegex(ValueError,"TSA_STATUS"):a.parse_signed_time(detail)
    def test_time_drift_and_deadline(self):
        for detail in (DETAIL.replace("04:04:17","04:04:18"),
                       DETAIL.replace("Dec  5 04:04:17","Dec  6 16:00:00")):
            with self.assertRaisesRegex(ValueError,"TSA_TIME_PIN"):a.parse_signed_time(detail)
    def test_pinned_bytes_and_size(self):
        with tempfile.TemporaryDirectory() as t:
            p=Path(t)/"proof";p.write_bytes(b"abc")
            pin=hashlib.sha256(b"abc").hexdigest()
            self.assertEqual(a.read_pin(p,pin),b"abc")
            with self.assertRaisesRegex(ValueError,"FILE_SIZE"):a.read_pin(p,pin,2)
            p.write_bytes(b"abd")
            with self.assertRaisesRegex(ValueError,"PIN_MISMATCH"):a.read_pin(p,pin)
    def test_report_does_not_promote(self):
        r,c=fixture();a.check_report(r,c)
        for key,val in (("signature_verified",False),("profitability_verified",True),
                        ("certificate_revocation_verified",True),("receipt_sha256","0"*64)):
            r,c=fixture();r[key]=val
            with self.assertRaisesRegex(ValueError,"REPORT_SCOPE"):a.check_report(r,c)
    def test_commitment_scope(self):
        for key,val in (("primary_stride_windows",1),("trade_authorized",True),
                        ("signal_generation_kind","PROSPECTIVE")):
            r,c=fixture();c[key]=val
            with self.assertRaisesRegex(ValueError,"COMMITMENT_SCOPE"):a.check_report(r,c)

if __name__=="__main__":unittest.main()
