import hashlib
import json
from pathlib import Path
import tempfile
import unittest
import numpy as np
from scripts import v114b_arm_host_probe as b
from scripts import v114a_cloud_portability_preflight as a

class HostProbe(unittest.TestCase):
    def test_ranked_probe_matches_existing_engine(self):
        x=np.asarray([[((i*17+j*13+i*j*3)%101-50)/50 for j in range(15)]
            for i in range(64)],dtype=float)
        np.testing.assert_array_equal(b.ranked_probe(),a.v.c.cross_rank(x))
        np.testing.assert_array_equal(b.midrank(np.ones((5,15))),np.zeros((5,15)))
        with self.assertRaises(ValueError):b.midrank(np.full((2,15),np.nan))

    def test_score_matches_existing_engine(self):
        p={"mean":[0.]*15,"scale":[1.]*15,"coefficients":[(i-7)/100 for i in range(15)],"intercept":.01}
        x=b.ranked_probe()
        np.testing.assert_array_equal(b.score(x,p),a.v.b.score_ranked(x,p))
        with self.assertRaises(ValueError):b.score(x,{**p,"scale":[0.]*15})

    def test_bom_and_byte_pin(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)/"reference.json"
            raw=b"\xef\xbb\xbf"+json.dumps({"synthetic":True}).encode()
            p.write_bytes(raw)
            sha=hashlib.sha256(raw).hexdigest()
            self.assertEqual(b.read_pinned(p,sha),{"synthetic":True})
            p.write_bytes(raw+b" ")
            with self.assertRaisesRegex(ValueError,"INPUT_PIN"):b.read_pinned(p,sha)

    def test_tolerance_does_not_hide_rank_drift(self):
        ref=np.arange(64,dtype=float);ref[0]=ref[1]
        cur=ref.copy()
        self.assertTrue(b.compare(cur,ref)["pass"])
        cur[1]+=1e-13
        q=b.compare(cur,ref)
        self.assertLess(q["max_absolute_difference"],b.EPS)
        self.assertFalse(q["rank_order_equal"])
        self.assertFalse(q["pass"])
        with self.assertRaises(ValueError):b.compare(np.zeros(63),ref)

if __name__=="__main__":unittest.main()
