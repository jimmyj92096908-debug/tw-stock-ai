import unittest
from tempfile import TemporaryDirectory
from pathlib import Path
from scripts.v51_action_summer_expansion import plan,run,OUTPUT
from tests.test_v51_action_history_pilot import payload

class SummerExpansion(unittest.TestCase):
    def test_fixed_target_scope(self):
        t=plan()
        self.assertEqual(len(t),24)
        self.assertEqual(len(set(t)),24)
        self.assertEqual({m for m,k,a,b in t},{"twse"})
        self.assertEqual({a.year for m,k,a,b in t},set(range(2023,2027)))
        self.assertEqual({a.month for m,k,a,b in t},{6,7,8})
    def test_dedup_and_readback_no_overwrite(self):
        with TemporaryDirectory() as root:
            calls=[]
            old={("twse","2330","2023-06-01","CASH_DIVIDEND_CANDIDATE")}
            def fetch(m,k,a,b):
                calls.append((m,k,a,b))
                return payload(a.isoformat()) if k=="ex" else b'{"stat":"no data"}'
            kwargs={"fetcher":fetch,"pause":lambda _:None,"baseline_reader":lambda *_:(old,[])}
            r=run(root,["2023-06-01"],True,**kwargs)
            self.assertEqual(r["receipt_pairs_verified"],24)
            self.assertEqual(r["candidate_identities"],12)
            self.assertEqual(r["new_candidate_identities"],11)
            self.assertEqual(r["combined_candidate_count"],12)
            self.assertEqual(r["duplicate_baseline_identities"],1)
            self.assertEqual(r["outcomes"],{"parsed_nonempty":12,"unverified_status":12})
            self.assertEqual(run(root,["2023-06-01"],False,**kwargs),r)
            with self.assertRaises(FileExistsError):
                run(root,["2023-06-01"],True,**kwargs)
            self.assertEqual(len(calls),24)
            f=Path(root)/OUTPUT/"twse-ex-2023-06.response.json"
            f.write_bytes(f.read_bytes()+b" ")
            with self.assertRaises(ValueError):
                run(root,["2023-06-01"],False,**kwargs)
    def test_partial_batch_stops(self):
        with TemporaryDirectory() as root:
            calls=[]
            def fail(*args):
                calls.append(args)
                raise ValueError("HTTP_STATUS")
            kwargs={"fetcher":fail,"pause":lambda _:None,"baseline_reader":lambda *_:(set(),[])}
            with self.assertRaisesRegex(ValueError,"PARTIAL_BATCH_PRESERVED"):
                run(root,["2023-06-01"],True,**kwargs)
            self.assertEqual(len(calls),1)
            with self.assertRaisesRegex(ValueError,"BATCH_INCOMPLETE"):
                run(root,["2023-06-01"],False,**kwargs)
