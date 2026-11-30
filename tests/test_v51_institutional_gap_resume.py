import ssl
import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.error import URLError,HTTPError
from scripts.v51_institutional_gap_resume import tls_context,error,retrieve,RESUME,TP_COUNTS

class Resume(unittest.TestCase):
    def test_tls_checks(self):
        c=tls_context()
        self.assertTrue(c.check_hostname)
        self.assertEqual(c.verify_mode,ssl.CERT_REQUIRED)
        self.assertEqual(error(URLError(ssl.SSLError("test")))["reason_type"],"SSLError")
    def test_optional_ssl_attributes_and_http_error(self):
        plain=ssl.SSLError("test")
        self.assertIsNone(error(plain)["ssl_reason"])
        cert=ssl.SSLCertVerificationError("test")
        self.assertIsNone(error(URLError(cert))["certificate_verify_code"])
        self.assertIsNone(error(URLError(cert))["ssl_reason"])
        cert.verify_code=20
        cert.reason="CERTIFICATE_VERIFY_FAILED"
        r=error(URLError(cert))
        self.assertEqual(r["certificate_verify_code"],20)
        self.assertEqual(r["ssl_reason"],"CERTIFICATE_VERIFY_FAILED")
        cert.reason="private/path"
        self.assertIsNone(error(cert)["ssl_reason"])
        self.assertEqual(error(HTTPError("https://www.twse.com.tw",429,"limited",{},None))["http_status"],429)
        self.assertEqual(error(URLError("network failure"))["reason_type"],"str")
    def test_stop_and_preserve(self):
        with TemporaryDirectory() as tmp:
            root=Path(tmp);calls=[]
            def fail(p):
                calls.append(p)
                raise URLError(ssl.SSLError("test"))
            r=retrieve(root,fetcher=fail,pause=lambda _:None)
            self.assertEqual(r["http_request_attempts"],1)
            self.assertEqual(r["tpex_http_requests"],0)
            saved=json.loads((root/RESUME/"report.json").read_text(encoding="utf-8"))
            self.assertEqual(saved,r)
            self.assertEqual(saved["entries"][0]["status"],"blocked")
            self.assertIsNone(saved["entries"][0]["ssl_reason"])
            with self.assertRaises(FileExistsError):
                retrieve(root,fetcher=fail,pause=lambda _:None)
            self.assertEqual(len(calls),1)
    def test_prior_counts(self):
        self.assertEqual(len(TP_COUNTS),24)
        self.assertEqual(sum(TP_COUNTS),18032)
