import base64
import sys
import unittest
from copy import deepcopy
from datetime import datetime,timezone
from pathlib import Path
from unittest.mock import patch
from scripts import v113h10_windows_credential as c

class Credential(unittest.TestCase):
    @unittest.skipUnless(sys.platform=="win32","Native Windows DPAPI required")
    def test_native_roundtrip_tamper_and_wrong_entropy(self):
        self.assertEqual(c.probe(),{"synthetic_dpapi_roundtrip":True,
            "ciphertext_tamper_rejected":True,"wrong_entropy_rejected":True,
            "synthetic_credential_persisted":False})

    def test_key_length_guard_before_native(self):
        with patch.object(c,"native") as native:
            for key in (b"",b"x"*31,b"x"*33,"x"*32):
                with self.assertRaisesRegex(ValueError,"CONTINUATION_KEY_SCOPE"):c.protect(key)
            native.assert_not_called()

    def test_binding_before_decryption(self):
        with patch.object(c,"native",return_value=b"opaque") as native:
            obj=c.protect(b"a"*32)
            native.reset_mock()
            for key in ("kind","checkpoint_marker_sha256","artifact_sha256","scope"):
                wrong={**obj,key:"changed"}
                with self.assertRaisesRegex(ValueError,"CREDENTIAL_BINDING"):c.recover(wrong)
            with self.assertRaisesRegex(ValueError,"CREDENTIAL_BINDING"):
                c.recover({**obj,"extra":"field"})
            native.assert_not_called()

    def test_encoding_and_length(self):
        with patch.object(c,"native",return_value=b"opaque") as native:
            obj=c.protect(b"a"*32);native.reset_mock()
            for data in ("!", "", "A"*100000,"YQ"):
                with self.assertRaisesRegex(ValueError,"CREDENTIAL_(ENCODING|SIZE)"):
                    c.recover({**obj,"ciphertext_b64":data})
            native.assert_not_called()
            with self.assertRaisesRegex(ValueError,"CONTINUATION_KEY_SCOPE"):c.recover(obj)

    def test_mocked_custody_no_plaintext_fields(self):
        key=b"x"*32
        with patch.object(c,"native",side_effect=[b"opaque",key]) as native:
            obj=c.protect(key)
            self.assertEqual(base64.b64decode(obj["ciphertext_b64"]),b"opaque")
            self.assertEqual(c.recover(obj),key)
            self.assertEqual(native.call_args_list[1].kwargs,{"decrypt":True})
            self.assertNotIn(key.decode(),str(obj))

    def test_early_run_does_not_open_credentials(self):
        with patch.object(c,"load") as load:
            with self.assertRaisesRegex(ValueError,"CAPTURE_NOT_YET_ALLOWED"):
                c.run_day(Path("unused"),"2026-12-07",lambda:datetime(2026,12,5,12,tzinfo=timezone.utc))
            load.assert_not_called()

    def test_missed_or_partial_day_stops_before_credential(self):
        now=lambda:datetime(2026,12,8,12,5,tzinfo=timezone.utc)
        with patch.object(c.m,"progress",return_value={"status":"MISSED_SESSION_REVIEW","next_scheduled_date":"2026-12-07"}),patch.object(c,"load") as load:
            with self.assertRaisesRegex(ValueError,"AUTOMATION_REVIEW_REQUIRED"):
                c.run_day(Path("unused"),"2026-12-07",now)
            load.assert_not_called()

if __name__=="__main__":unittest.main()
