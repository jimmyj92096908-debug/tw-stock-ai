import tempfile
import unittest
from pathlib import Path
from scripts import v51_offline_launch as launch

class OfflineLaunch(unittest.TestCase):
    def fixture(self,root):
        for name in (launch.SEED,launch.CHIP,launch.MANIFEST,"v51-fundamentals-"+launch.SIGNAL+".v51seed","key"):
            (root/name).write_bytes(b"fixture")
        (root/launch.CALENDAR).mkdir()
        return root/"key"

    def test_partial_and_full_choose_offline(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)
            vault=self.fixture(root)
            a=launch.arguments(root,vault)
            self.assertIn("--partial-research",a)
            self.assertIn("--use-fundamentals-cache",a)
            self.assertNotIn("--with-fundamentals",a)
            self.assertNotIn("--save-fundamentals-cache",a)
            marker=root/"v51-daily-complete-20261201-fixture.v51seed"
            marker.touch()
            b=launch.arguments(root,vault)
            self.assertNotIn("--partial-research",b)
            self.assertEqual(b[b.index("--marker")+1],str(marker))
            (root/"v51-daily-complete-20261201-other.v51seed").touch()
            with self.assertRaisesRegex(ValueError,"LAUNCH_MULTIPLE_MARKERS"):
                launch.arguments(root,vault)

    def test_missing_cache_refuses(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)
            vault=self.fixture(root)
            (root/("v51-fundamentals-"+launch.SIGNAL+".v51seed")).unlink()
            with self.assertRaisesRegex(ValueError,"LAUNCH_REQUIRED_FILE_MISSING"):
                launch.arguments(root,vault)

    def test_connection_string_not_inherited(self):
        source={"DATABASE_URL":"fixture-secret","LOCALAPPDATA":"fixture"}
        a=launch.child_env(source)
        self.assertNotIn("DATABASE_URL",a)
        self.assertEqual(a["TWSE_KEY_GUI_PROMPT"],"1")
        self.assertIn("DATABASE_URL",source)
