import unittest
from datetime import date,timedelta
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
import hashlib
from scripts import v113f1_checkpoint_resume as x
from scripts.v51_institutional_daily_windows import TWSE_FIELDS,TPEX_FIELDS

def fixture():
    day="2026-12-07"
    last=date.fromisoformat(x.f.DAY)
    cal=[(last-timedelta(days=i)).isoformat() for i in range(259,-1,-1)]
    records=[];state=[]
    prices={("twse","quote"):{},("tpex","regular"):{},("tpex","full"):{}}
    rows={"twse":[],"tpex":[]}
    for m,base in (("tpex",3000),("twse",2000)):
        for i in range(12):
            s=str(base+i);k=m,s
            r={"market":m,"stock_id":s,"scale":["1","1"],
               "adjusted":[[d,10.,11.,9.,10.5,10000] for d in cal],
               "raw20":[[d,100000,105000,10000] for d in cal[-20:]],
               "technical":[0.]*12}
            records.append(r);state.append([m,s,[[1,2,3] for _ in range(20)]])
            bar={"market":m,"stock_id":s,"open":10.,"high":11.,"low":9.,"close":10.5,"volume":10000}
            for key in (("twse","quote"),) if m=="twse" else (("tpex","regular"),("tpex","full")):
                prices[key][k]=dict(bar)
            rows[m].append([s,"synthetic"]+[0]*(17 if m=="twse" else 22))
    bodies={"twse":{"date":"20261207","stat":"OK","fields":list(TWSE_FIELDS),"data":rows["twse"]},
            "tpex":{"date":"20261207","stat":"ok","tables":[{"date":"115/12/07","fields":list(TPEX_FIELDS),"columnNum":25,"data":rows["tpex"]},{}]}}
    chip=x.a.queue.normalized_next([x.daily.pack_state(r) for r in records],x.f.queue_sums(state),cal[-1])
    return cal,records,chip,state,{"prices":prices,"affected":set(),"bodies":bodies},day,cal+[day]

class Resume(unittest.TestCase):
    def test_ciphertext_size_and_pin(self):
        with TemporaryDirectory() as t:
            p=Path(t)/"cipher";p.write_bytes(b"abc")
            sha=hashlib.sha256(b"abc").hexdigest()
            x.checked_file(p,3,sha)
            with self.assertRaisesRegex(ValueError,"CHECKPOINT_CIPHERTEXT_PIN"):x.checked_file(p,4,sha)
            p.write_bytes(b"abd")
            with self.assertRaisesRegex(ValueError,"CHECKPOINT_CIPHERTEXT_PIN"):x.checked_file(p,3,sha)

    def test_incomplete_marker_rejected(self):
        with self.assertRaisesRegex(ValueError,"CHECKPOINT_MARKER_SCOPE"):
            x.validate_marker({"status":"V113F_DEC04_ENCRYPTED_CHECKPOINT_COMPLETE"})

    def test_synthetic_one_day_transition(self):
        args=fixture();before=deepcopy(args)
        g,r,c,q,counts=x.advance_candidate(*args,minimum=1)
        self.assertEqual(args,before)
        self.assertEqual([z["joined_feature_rows"] for z in g],[12,12])
        self.assertEqual(len(r),24)
        self.assertEqual(len(c),24)
        self.assertEqual(len(q),24)
        self.assertTrue(all(z["date"]==args[5] and z["chip_source_date"]==x.f.DAY for z in g))
        self.assertTrue(all(z["raw20"][-1][0]==args[5] for z in r))
        self.assertTrue(all(z[2][-1]==[0,0,0] for z in q))
        self.assertTrue(all(z[2]==[.000095,.00019,.000285] for z in c))
        self.assertEqual(g[0]["rows"][0]["features"][-3:],args[2][12][2])

    def test_date_and_calendar_rejected(self):
        args=list(fixture());args[-1]=args[0]+["2026-12-08"]
        with self.assertRaisesRegex(ValueError,"NEXT_SESSION_SCOPE"):x.advance_candidate(*args,minimum=1)

    def test_prior_chip_drift_rejected(self):
        args=fixture();args[2][0][2][0]+=1
        with self.assertRaisesRegex(ValueError,"PARENT_CHIP_PARITY"):x.advance_candidate(*args,minimum=1)

    def test_wrong_institutional_date_rejected(self):
        args=fixture();args[4]["bodies"]["twse"]["date"]="20261204"
        with self.assertRaises(ValueError):x.advance_candidate(*args,minimum=1)

    def test_missing_price_or_action_not_imputed(self):
        args=fixture()
        args[4]["affected"].add(("twse","2000"))
        del args[4]["prices"]["tpex","regular"]["tpex","3000"]
        g,r,c,q,counts=x.advance_candidate(*args,minimum=1)
        self.assertEqual(len(r),22)
        self.assertEqual(len(c),22)
        self.assertEqual(counts["twse"]["observed_action_quarantined"],1)
        self.assertEqual(counts["tpex"]["missing_or_scope_mismatch"],1)
        self.assertNotIn("2000",{z["stock_id"] for z in g[0]["rows"]})
        self.assertNotIn("3000",{z["stock_id"] for z in g[1]["rows"]})

if __name__=="__main__":unittest.main()
