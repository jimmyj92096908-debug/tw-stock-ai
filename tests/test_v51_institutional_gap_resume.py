import ssl
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.error import URLError
from scripts.v51_institutional_gap_resume import tls_context,error,retrieve,RESUME,TP_COUNTS

class Resume(unittest.TestCase):
    def test_tls_checks(self):
        c=tls_context()
        self.assertTrue(c.check_hostname)
        self.assertEqual(c.verify_mode,ssl.CERT_REQUIRED)
        self.assertEqual(error(URLError(ssl.SSLError("test")))["reason_type"],"SSLError")
    def test_stop_and_preserve(self):
        with TemporaryDirectory() as tmp:
            root=Path(tmp);calls=[]
            def fail(p):
                calls.append(p)
                raise URLError(ssl.SSLError("test"))
            r=retrieve(root,fetcher=fail,pause=lambda _:None)
            self.assertEqual(r["http_request_attempts"],1)
            self.assertEqual(r["tpex_http_requests"],0)
            self.assertTrue((root/RESUME/"report.json").is_file())
            with self.assertRaises(FileExistsError):
                retrieve(root,fetcher=fail,pause=lambda _:None)
            self.assertEqual(len(calls),1)
    def test_prior_counts(self):
        self.assertEqual(len(TP_COUNTS),24)
        self.assertEqual(sum(TP_COUNTS),18032)
