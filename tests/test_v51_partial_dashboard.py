import hashlib
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from scripts import v51_local_dashboard as ui
from scripts import v51_daily_partial_recovery as recovery
from tests import test_v51_research_settlement as fixture

class PartialDashboard(unittest.TestCase):
    def test_partial_verified_rankings_and_explicit_unknown(self):
        scores,_,_=fixture.fixture()
        raw=b"fixture"
        report={"archive_ciphertext_sha256":hashlib.sha256(raw).hexdigest(),
                "research_scores_sha256":ui.digest(scores),"technical_rows":10,
                "joined_rows":10,"research_score_rows":20,
                "joined_by_market":{"twse":5,"tpex":5}}
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)
            (root/recovery.REPORT).write_text(json.dumps(report),encoding="utf-8")
            archive=root/"a.v51seed"
            archive.write_bytes(raw)
            with patch.object(recovery,"verify_partial",return_value=(archive,None,[{}]*10,{})) as verify,patch.object(ui,"open_state",return_value={"scores":scores}),patch.object(recovery,"retrieve",side_effect=AssertionError("network forbidden")):
                snap=ui.partial_snapshot(root,b"x"*32,[],{},[])
                verify.assert_called_once()
                self.assertIsNone(snap["counts"]["next_chip_rows"])
                self.assertFalse(snap["trade_authorized"])
                page=ui.render(snap).decode()
                self.assertIn("部分完成",page)
                self.assertIn("尚未取得",page)
                self.assertIn("禁止下一交易日續接",page)
                self.assertEqual(page.count("<tbody>"),2)
                with self.assertRaisesRegex(ValueError,"DASHBOARD_PARTIAL_STATUS"):
                    ui.render({**snap,"partial_bundle":False})
                archive.write_bytes(b"tampered")
                with self.assertRaisesRegex(ValueError,"DASHBOARD_PARTIAL_ARCHIVE_DRIFT"):
                    ui.partial_snapshot(root,b"x"*32,[],{},[])

    def test_failed_partial_verification_never_reads_scores(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)
            (root/recovery.REPORT).write_text("{}",encoding="utf-8")
            with patch.object(recovery,"verify_partial",side_effect=ValueError("fixture reject")),patch.object(ui,"open_state") as op:
                with self.assertRaisesRegex(ValueError,"fixture reject"):
                    ui.partial_snapshot(root,b"x"*32,[],{},[])
                op.assert_not_called()
