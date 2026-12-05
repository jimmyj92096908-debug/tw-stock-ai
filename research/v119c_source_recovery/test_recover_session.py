import hashlib
import tempfile
import unittest
from pathlib import Path
from recover_session import collect, save_private, MARKERS

S = '\n'.join(['# '+m for m in MARKERS] + ['raise RuntimeError("NEVER_RUN")'])+'\n'

def wrap(s): return "@'\n"+s+"'@ | & $py -\n"

class Recovery(unittest.TestCase):
    def test_live(self):
        r,s=collect([S], ''); self.assertEqual(s,S); self.assertEqual(r['live_valid_candidates'],1); self.assertFalse(r['source_executed'])
    def test_disk(self):
        r,s=collect([],wrap(S)); self.assertEqual(s,S); self.assertEqual(r['live_valid_candidates'],0)
    def test_parity(self):
        r,s=collect([S.replace('\n','\r\n')],wrap(S)); self.assertEqual(s,S);self.assertEqual(r['unique_valid_candidates'],1)
    def test_ambiguous(self):
        r,s=collect([S+'x=2\n'],wrap(S)); self.assertIsNone(s);self.assertEqual(r['unique_valid_candidates'],2)
    def test_missing(self):
        r,s=collect([],MARKERS[0]);self.assertIsNone(s);self.assertEqual(r['disk_marker_presence_count'],1)
    def test_invalid(self):
        self.assertIsNone(collect([S+'if :\n'], '')[1])
    def test_schema(self):
        for v in ('x',{},[1]):
            with self.assertRaises(ValueError): collect(v,'')
    def test_save(self):
        with tempfile.TemporaryDirectory() as d:
            n,h=save_private(d,S);p=Path(d)/n/'recovered-v119a.py.txt';self.assertEqual(p.read_bytes(),S.encode());self.assertEqual(h,hashlib.sha256(S.encode()).hexdigest());self.assertNotEqual(save_private(d,S)[0],n)
    def test_repo_blocked(self):
        with tempfile.TemporaryDirectory() as d:
            (Path(d)/'.git').mkdir()
            with self.assertRaises(ValueError):save_private(d,S)
    def test_redaction(self):
        r,s=collect([S], ''); self.assertNotIn('NEVER_RUN',str(r));self.assertFalse(r['original_execution_identity_verified']); self.assertEqual(r['model_release'],'BLOCKED')

if __name__=='__main__':unittest.main()
