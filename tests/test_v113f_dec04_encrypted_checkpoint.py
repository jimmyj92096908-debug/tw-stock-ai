import unittest
from copy import deepcopy
from datetime import date,timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from cryptography.exceptions import InvalidTag
from scripts import v113f_dec04_encrypted_checkpoint as f

def fixture():
    day=date.fromisoformat(f.d.CUTOFF)
    cal=[(day-timedelta(days=i)).isoformat() for i in range(1215,-1,-1)]+list(f.d.DATES)
    r={"market":"twse","stock_id":"2330","scale":["1","1"],
        "adjusted":[[d,100.,102.,99.,101.,10000] for d in cal[-240:]],
        "raw20":[[d,1000000,1010000,10000] for d in cal[-20:]],
        "technical":[0.]*12}
    q=[["twse","2330",[[1,2,3] for _ in range(20)]]]
    c=f.a.queue.normalized_next([f.daily.pack_state(r)],f.queue_sums(q),f.DAY)
    return cal,[r],c,q,{"sessions":[{"next_normalized_chip_rows":len(c)}]}

class Checkpoint(unittest.TestCase):
    def test_strict20_sums(self):
        q=[["tpex","6488",[[1,2,3]]],["twse","2330",[[1,-2,3]]*20]]
        self.assertEqual(f.queue_sums(q),{("twse","2330"):(20,-40,60)})
    def test_invalid_queue_rows(self):
        for q in ([["twse","1589",[[1,2,3]]]],
                  [["twse","2330",[[True,2,3]]]],
                  [["twse","2330",[[1,2,3]]*21]]):
            with self.assertRaises(ValueError):f.queue_sums(q)
    def test_queue_order_and_duplicate(self):
        row=["twse","2330",[[1,2,3]]]
        for q in ([row,row],[row,["tpex","6488",[[1,2,3]]]]):
            with self.assertRaisesRegex(ValueError,"QUEUE_ORDER"):f.queue_sums(q)
    def test_final_state_chip_parity(self):
        cal,r,c,q,s=fixture()
        with patch.object(f.d,"TECH",(1,0)):
            packed,proof=f.validate_final(r,c,q,cal,s)
            self.assertEqual(len(packed),1)
            self.assertEqual(proof["technical_extension_rows"],1)
            self.assertEqual(proof["signal_date"],f.DAY)
            changed=deepcopy(q);changed[0][2][0][0]+=1000
            with self.assertRaisesRegex(ValueError,"CHECKPOINT_CHIP_PARITY"):
                f.validate_final(r,c,changed,cal,s)
    def test_final_state_date_and_roster(self):
        cal,r,c,q,s=fixture()
        with patch.object(f.d,"TECH",(1,0)):
            with self.assertRaisesRegex(ValueError,"CHECKPOINT_CALENDAR"):
                f.validate_final(r,c,q,cal[:-1],s)
            with self.assertRaisesRegex(ValueError,"CHECKPOINT_COUNTS"):
                f.validate_final(r+r,c,q,cal,s)
    def test_encrypted_chip_readback_wrong_key_and_overwrite(self):
        with TemporaryDirectory() as t:
            path=Path(t)/"test.v51seed"
            payload={"kind":"synthetic","queue":[["twse","2330",[[1,2,3]]]]}
            key=b"a"*32
            sha=f.daily.seal(path,key,payload)
            self.assertEqual(f.file_sha(path),sha)
            self.assertEqual(f.daily.open_state(path.read_bytes(),key),payload)
            with self.assertRaises(InvalidTag):f.daily.open_state(path.read_bytes(),b"b"*32)
            with self.assertRaises(ValueError):f.daily.seal(path,key,payload)
            self.assertEqual(f.file_sha(path),sha)

if __name__=="__main__":unittest.main()
