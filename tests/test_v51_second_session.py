import unittest
from datetime import datetime,timezone
from pathlib import Path
import tempfile
from unittest.mock import patch
from scripts import v51_second_session as s

class SecondSession(unittest.TestCase):
    def test_gate(self):
        t=datetime(2026,12,2,12,30,tzinfo=timezone.utc)
        self.assertTrue(s.gate(t))
        self.assertFalse(s.gate(t.replace(minute=29)))
        self.assertFalse(s.gate(t.replace(day=1)))
        self.assertFalse(s.gate(t.replace(day=3)))
        with self.assertRaises(ValueError):
            s.gate(t.replace(tzinfo=None))

    def test_plan_and_no_repeat(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)
            (root/s.MARKER).touch()
            with patch.object(s,"file_meta",return_value={"sha256":s.MARKER_SHA}):
                t=datetime(2026,12,2,12,30,tzinfo=timezone.utc)
                self.assertEqual(s.plan(root,root/"key",t.replace(minute=29))[1],[])
                status,args=s.plan(root,root/"key",t)
                self.assertEqual(status,"SECOND_READY_FOR_EXPLICIT_RESEARCH_RETRIEVAL")
                self.assertIn(s.TAIL_SHA,args)
                self.assertIn("--retrieve-after-close",args)
                (root/s.REPORT).with_suffix("").mkdir()
                self.assertEqual(s.plan(root,root/"key",t)[0],"SECOND_EXISTING_ATTEMPT_PRESERVED")
                (root/s.COMPLETE).touch()
                self.assertEqual(s.plan(root,root/"key",t)[0],"SECOND_MARKER_EXISTS_REVIEW_REQUIRED")

    def test_parent_pin(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)
            t=datetime(2026,12,2,12,30,tzinfo=timezone.utc)
            with self.assertRaisesRegex(ValueError,"SECOND_PARENT_ROSTER"):
                s.plan(root,root/"key",t)
            (root/s.MARKER).touch()
            with patch.object(s,"file_meta",return_value={"sha256":"bad"}):
                with self.assertRaisesRegex(ValueError,"SECOND_PARENT_PIN"):
                    s.plan(root,root/"key",t)

    def test_tail_preserve(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)
            s.ensure_tail(root)
            s.ensure_tail(root)
            self.assertEqual((root/s.TAIL_NAME).read_bytes(),s.TAIL)
            (root/s.TAIL_NAME).write_bytes(b"[]")
            with self.assertRaisesRegex(ValueError,"SECOND_TAIL_DRIFT"):
                s.ensure_tail(root)
