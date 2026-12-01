import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from scripts import v51_daily_partial_recovery as recovery

class PartialRecovery(unittest.TestCase):
    def test_pin_rejects_missing_or_changed_report(self):
        for r in ({},{**recovery.PINS,"research_score_rows":2857},
                  {**recovery.PINS,"trade_authorized":True}):
            with self.assertRaisesRegex(ValueError,"RECOVERY_PIN_DRIFT"):
                recovery.admit(r)

    def test_existing_marker_prevents_network(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)
            (root/"v51-daily-complete-20261201-existing.v51seed").write_bytes(b"x")
            with patch.object(recovery,"retrieve") as fetch:
                with self.assertRaisesRegex(ValueError,"RECOVERY_ALREADY_COMPLETED"):
                    recovery.finish(root,b"x"*32,[],{},[],[],{},root,root/"out.json",
                                    root/"chip.v51seed",root/"marker.v51seed")
                fetch.assert_not_called()

    def test_failed_preflight_prevents_network_and_publication(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)
            with patch.object(recovery,"verify_partial",side_effect=ValueError("fixture parity failure")),patch.object(recovery,"retrieve") as fetch:
                with self.assertRaisesRegex(ValueError,"fixture parity failure"):
                    recovery.finish(root,b"x"*32,[],{},[],[],{},root,root/"out.json",
                                    root/"chip.v51seed",root/"marker.v51seed")
                fetch.assert_not_called()
                self.assertFalse((root/"out.json").exists())
                self.assertFalse((root/"marker.v51seed").exists())
