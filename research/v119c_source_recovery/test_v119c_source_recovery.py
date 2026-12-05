import hashlib
import json
from pathlib import Path
import tempfile
import unittest
from v119c_source_recovery import inspect, read_history, MARKERS

SRC='\n'.join(['# '+m for m in MARKERS]+['stock_id = "PRIVATE_EXAMPLE"','raise RuntimeError("NEVER_EXECUTE")'])+'\n'
def wrap(s): return "@'\n"+s+"'@ | & $py -\n"
class Recovery(unittest.TestCase):
    def test_plain(self):
        r,s=inspect(wrap(SRC)); self.assertEqual(s,SRC); self.assertEqual(r['unique_valid_candidates'],1)
        self.assertEqual(r['source_sha256'],hashlib.sha256(SRC.encode()).hexdigest())
    def test_history_escape(self):
        r,s=inspect('\n'.join(x+'`' for x in wrap(SRC).splitlines())); self.assertEqual(s,SRC)
    def test_transcript(self):
        r,s=inspect('\n'.join('>> '+x for x in wrap(SRC).splitlines())); self.assertEqual(s,SRC)
    def test_duplicate(self): self.assertEqual(inspect(wrap(SRC)*2)[0]['unique_valid_candidates'],1)
    def test_ambiguous(self):
        r,s=inspect(wrap(SRC)+wrap(SRC+'x=2\n')); self.assertIsNone(s);self.assertEqual(r['unique_valid_candidates'],2)
    def test_incomplete(self): self.assertIsNone(inspect("@'\n"+SRC)[1])
    def test_invalid_python(self): self.assertIsNone(inspect(wrap(SRC+'if :\n'))[1])
    def test_missing_marker(self): self.assertIsNone(inspect(wrap('x=1\n'))[1])
    def test_redaction_no_execute(self):
        r,s=inspect(wrap(SRC)); out=json.dumps(r); self.assertNotIn('PRIVATE_EXAMPLE',out);self.assertNotIn('NEVER_EXECUTE',out);self.assertFalse(r['source_executed']);self.assertEqual(r['model_release'],'BLOCKED')
    def test_encodings(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'history.txt'
            for enc in ('utf-8-sig','utf-16'):
                p.write_text(wrap(SRC),encoding=enc); self.assertEqual(inspect(read_history(p))[1],SRC)
if __name__=='__main__': unittest.main()
