import unittest
from datetime import datetime,timezone
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from scripts import v113h11_standby_scheduler as s

class Standby(unittest.TestCase):
    def test_plan_has_no_activation_or_privilege_escalation(self):
        p=s.PLAN
        self.assertFalse(p["enabled"])
        self.assertFalse(p["research_run_authorized"])
        self.assertFalse(p["real_credential_provisioned"])
        self.assertEqual(p["run_level"],"Limited")
        self.assertEqual(p["logon_type"],"Interactive")
        self.assertEqual(p["multiple_instances"],"IgnoreNew")
        self.assertFalse(p["start_when_available"])

    def test_due_day_never_unlocks_or_runs(self):
        with TemporaryDirectory() as t,patch.object(s.c,"load") as load,patch.object(s.c,"run_day") as run,patch.object(s.c,"provision") as provision:
            r=s.observe(Path(t),datetime(2026,12,7,12,5,tzinfo=timezone.utc))
            self.assertEqual(r["status"],"DUE_MANUAL_RESEARCH_RUN")
            self.assertFalse(r["research_run_authorized"])
            self.assertFalse(r["credential_opened"])
            self.assertFalse(r["network_requested"])
            self.assertFalse(r["trade_authorized"])
            load.assert_not_called();run.assert_not_called();provision.assert_not_called()

    def test_no_missed_session_catchup(self):
        with TemporaryDirectory() as t:
            r=s.observe(Path(t),datetime(2026,12,8,12,5,tzinfo=timezone.utc))
            self.assertEqual(r["status"],"MISSED_SESSION_REVIEW")
            self.assertFalse(r["research_run_authorized"])
            self.assertEqual(list(Path(t).iterdir()),[])

    def test_parent_mismatch_refused(self):
        with patch.object(s.c,"preflight"),patch.object(s.m,"safe_file",return_value=Path("stub")),patch.object(s.v.c.b.a,"pinned",return_value={"status":"wrong"}):
            with self.assertRaisesRegex(ValueError,"PARENT_SCOPE"):
                s.preflight(Path("stub"))

if __name__=="__main__":unittest.main()
