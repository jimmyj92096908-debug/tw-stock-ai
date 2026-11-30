import json
import unittest
from tempfile import TemporaryDirectory
from pathlib import Path
from scripts.v51_action_final_gaps import plan,run,output,inspect_new,replay_new
from tests.test_v51_action_history_pilot import payload

class FinalGaps(unittest.TestCase):
    def test_scope(self):
        t=[x for i in (1,2,3) for x in plan(i)]
        self.assertEqual([len(plan(i)) for i in (1,2,3)],[24,23,23])
        self.assertEqual(len(set(t)),70)
        self.assertEqual({(m,k) for m,k,a,b in plan(1)},{("tpex","ex"),("tpex","reduction")})
        self.assertEqual({(m,k) for m,k,a,b in plan(2)+plan(3)},{("twse","reduction")})
    def test_specific_success_only(self):
        m,k,a,b=plan(1)[0]
        obj=json.loads(payload(a.isoformat()))
        obj={"stat":"ok","tables":[{"fields":obj["fields"],"data":obj["data"]}]}
        raw=json.dumps(obj).encode()
        st,events,n,out=inspect_new(raw,m,k,a,b)
        self.assertEqual((st,n,out),("parsed_nonempty",1,0))
        self.assertEqual(events[0][0][0],"tpex")
        self.assertEqual(inspect_new(raw,"twse","ex",a,b)[0],"unverified_status")
        self.assertEqual(inspect_new(b'{"stat":"no data"}',"twse","reduction",a,b)[0],"unverified_status")
        with self.assertRaises(ValueError):
            inspect_new(b'{"stat":"ok"}',m,k,a,b)
    def test_batch_replay_and_no_overwrite(self):
        with TemporaryDirectory() as root:
            calls=[]
            dates=sorted({a.isoformat() for m,k,a,b in plan(1)})
            def fetch(m,k,a,b):
                calls.append((m,k,a,b))
                return b'{"stat":"no data"}'
            kw={"fetcher":fetch,"pause":lambda _:None,"baseline_reader":lambda *_:(set(),[])}
            with self.assertRaises(ValueError):
                run(root,dates,2,True,**kw)
            r=run(root,dates,1,True,**kw)
            self.assertEqual(r["outcomes"],{"unverified_status":24})
            self.assertEqual(r["receipt_pairs_verified"],24)
            self.assertEqual(run(root,dates,1,False,**kw),r)
            with self.assertRaises(FileExistsError):
                run(root,dates,1,True,**kw)
            self.assertEqual(len(calls),24)
            f=next((Path(root)/output(1)).glob("*.response.json"))
            f.write_bytes(f.read_bytes()+b" ")
            with self.assertRaises(ValueError):
                run(root,dates,1,False,**kw)
