import tempfile
import unittest
from pathlib import Path
from scripts import v51_local_dashboard as ui
from tests import test_v51_daily_end_to_end as e2e

class LocalDashboard(unittest.TestCase):
    def test_preview_no_fabricated_scores(self):
        s=ui.render().decode()
        self.assertIn("尚無經驗收",s)
        self.assertIn("BLOCKED",s)
        self.assertNotIn("<tbody>",s)
        self.assertNotIn("<script",s)

    def test_loopback_host_and_token_guard(self):
        for path,host,ok in (("/abc","127.0.0.1:1234",True),
                             ("/abc","evil.example",False),
                             ("/other","127.0.0.1:1234",False),
                             ("/abc?x=1","127.0.0.1:1234",False)):
            self.assertEqual(ui.allowed(path,host,"127.0.0.1:1234","abc"),ok)

    def test_authenticated_fixture_rankings_and_blocked_flags(self):
        data=e2e.fixture()
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)
            _,marker,archive,_,_=e2e.DailyEndToEnd().run_fixture(root,data,e2e.SIGNAL)
            args=(root,marker,e2e.KEY,data[0]+[e2e.SIGNAL],data[-1],data[2])
            snap=ui.snapshot(*args)
            self.assertEqual(snap["counts"]["score_rows"],40)
            self.assertFalse(snap["trade_authorized"])
            html=ui.render(snap).decode()
            self.assertEqual(html.count("<tbody>"),2)
            self.assertIn("2000",html)
            self.assertIn("6000",html)
            self.assertNotIn("feature_rows",html)
            self.assertNotIn(str(root),html)
            with self.assertRaisesRegex(ValueError,"DASHBOARD_RELEASE_GUARD"):
                ui.render({**snap,"trade_authorized":True})
            raw=bytearray(archive.read_bytes())
            raw[-1]^=1
            archive.write_bytes(raw)
            with self.assertRaisesRegex(ValueError,"BUNDLE_MARKER_ARTIFACT_DRIFT"):
                ui.snapshot(*args)
