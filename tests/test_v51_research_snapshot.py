import unittest
from tempfile import TemporaryDirectory
from pathlib import Path
from cryptography.exceptions import InvalidTag
from scripts.v51_research_snapshot import write_snapshot,verify
KEY="ab"*32
DAYS=["2025-01-03","2025-01-06"]
ROWS=[("tpex","3105",DAYS[0],"10000,12000,9000,11000,1000"),("twse","2330",DAYS[1],"10000,12000,9000,11000,1000")]
COUNTS={"tpex":1,"twse":1}
class Snapshot(unittest.TestCase):
    def test_readback_and_no_overwrite(self):
        with TemporaryDirectory() as root:
            p=Path(root)/"test.v51enc"
            r=write_snapshot(p,KEY,ROWS,DAYS,COUNTS)
            self.assertEqual(r,verify(p,KEY,DAYS,COUNTS))
            before=p.read_bytes()
            with self.assertRaises(FileExistsError):
                write_snapshot(p,KEY,ROWS,DAYS,COUNTS)
            self.assertEqual(before,p.read_bytes())
            with self.assertRaises(InvalidTag):
                verify(p,"cd"*32,DAYS,COUNTS)
    def test_tamper_truncate_and_calendar(self):
        with TemporaryDirectory() as root:
            p=Path(root)/"test.v51enc"
            write_snapshot(p,KEY,ROWS,DAYS,COUNTS)
            original=p.read_bytes()
            with self.assertRaises(InvalidTag):
                verify(p,KEY,["2025-01-03","2025-01-07"],COUNTS)
            p.write_bytes(original[:-1])
            with self.assertRaises(ValueError):
                verify(p,KEY,DAYS,COUNTS)
            p.write_bytes(original[:-1]+bytes([original[-1]^1]))
            with self.assertRaises(InvalidTag):
                verify(p,KEY,DAYS,COUNTS)
    def test_bad_count_and_duplicate_cleanup(self):
        with TemporaryDirectory() as root:
            p=Path(root)/"test.v51enc"
            for rows in (ROWS[:1],[ROWS[0],ROWS[0]]):
                with self.assertRaises(ValueError):
                    write_snapshot(p,KEY,rows,DAYS,COUNTS)
                self.assertFalse(p.exists())
