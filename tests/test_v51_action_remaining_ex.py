import unittest
from tempfile import TemporaryDirectory
from pathlib import Path
from scripts.v51_action_remaining_ex import plan,run,output,START,END
from tests.test_v51_action_history_pilot import payload

class Remaining(unittest.TestCase):
    def test_scope(self):
        t=plan(1)+plan(2)
        self.assertEqual(len(t),46)
        self.assertEqual(len(set(t)),46)
        self.assertEqual({(m,k) for m,k,a,b in t},{("twse","ex")})
        self.assertEqual(min(a for m,k,a,b in t),START)
        self.assertEqual(max(b for m,k,a,b in t),END)
        self.assertFalse(any(a.month in (6,7,8) for m,k,a,b in t))
    def test_two_batches_replay_and_no_overwrite(self):
        with TemporaryDirectory() as root:
            calls=[]
            dates=sorted(a.isoformat() for m,k,a,b in plan(1)+plan(2))
            old={("twse","2330","2026-11-01","CASH_DIVIDEND_CANDIDATE")}
            def fetch(m,k,a,b):
                calls.append((m,k,a,b))
                return payload(a.isoformat())
            kwargs={"fetcher":fetch,"pause":lambda _:None,"baseline_reader":lambda *_:(old,[])}
            with self.assertRaises(ValueError):
                run(root,dates,2,True,**kwargs)
            r=run(root,dates,1,True,**kwargs)
            self.assertEqual(r["receipt_pairs_verified"],23)
            self.assertEqual(r["new_candidate_identities"],22)
            r=run(root,dates,2,True,**kwargs)
            self.assertEqual(r["combined_candidate_count"],46)
            self.assertEqual(r["new_candidate_identities"],23)
            self.assertEqual(run(root,dates,2,False,**kwargs),r)
            with self.assertRaises(FileExistsError):
                run(root,dates,2,True,**kwargs)
            self.assertEqual(len(calls),46)
            f=next((Path(root)/output(1)).glob("*.response.json"))
            f.write_bytes(f.read_bytes()+b" ")
            with self.assertRaises(ValueError):
                run(root,dates,2,False,**kwargs)
    def test_partial_no_second_batch(self):
        with TemporaryDirectory() as root:
            calls=[]
            def fail(*args):
                calls.append(args)
                raise ValueError("HTTP_STATUS")
            dates=sorted(a.isoformat() for m,k,a,b in plan(1)+plan(2))
            kwargs={"fetcher":fail,"pause":lambda _:None,"baseline_reader":lambda *_:(set(),[])}
            with self.assertRaisesRegex(ValueError,"PARTIAL_BATCH_PRESERVED"):
                run(root,dates,1,True,**kwargs)
            with self.assertRaisesRegex(ValueError,"BATCH_INCOMPLETE"):
                run(root,dates,2,True,**kwargs)
            self.assertEqual(len(calls),1)
