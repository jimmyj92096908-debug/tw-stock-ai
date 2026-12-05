import unittest
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from cryptography.exceptions import InvalidTag
from scripts import v113f2_daily_cycle_preflight as c
from tests.test_v113f1_checkpoint_resume import fixture
from tests.test_v113d6_post_cutoff_research_inference import fixture as model_fixture

def candidate():
    args=fixture()
    groups,r,chip,q,_=c.x.advance_candidate(*args,minimum=1)
    models=model_fixture()[1]
    scores=c.scores_for(groups,models,args[5],args[0][-1])
    return args[-1],r,chip,q,groups,scores

class DailyCycle(unittest.TestCase):
    def test_synthetic_price_precision_both_sessions(self):
        from scripts.v51_next_session_technical import scaled_prices
        from decimal import Decimal
        for i in (0,1):
            for base in (2000,3000):
                for j in range(12):
                    price=c.synthetic_close(str(base+j),i)
                    bar={"open":10.,"high":11.,"low":9.,"close":price}
                    self.assertEqual(scaled_prices(bar)[-1],100000+300*j+1000*i)
                    self.assertEqual(Decimal(str(price))*100,1000+3*j+10*i)
        with self.assertRaisesRegex(ValueError,"PRICE_PRECISION"):
            scaled_prices({"open":10.,"high":11.,"low":9.,"close":10.00001})
        with self.assertRaisesRegex(ValueError,"SYNTHETIC_ID_SCOPE"):
            c.synthetic_close("2099",0)

    def test_two_session_cycle(self):
        with TemporaryDirectory() as t:
            r=c.run(Path(t),model_fixture()[1])
            self.assertEqual((r["feature_rows"],r["score_rows"],r["checkpoint_reopens"]),(48,96,2))
            self.assertTrue(r["both_parent_checkpoints_reverified"])
            self.assertEqual(r["sessions"][1]["parent_marker_sha256"],r["sessions"][0]["marker_sha256"])
            self.assertEqual([x["selected_research_paths"] for x in r["sessions"]],[12,12])

    def test_group_tamper_and_lag(self):
        cal,r,chip,q,g,s=candidate()
        for changed in ("value","lag","label"):
            z=deepcopy(g)
            if changed=="value":z[0]["rows"][0]["features"][0]+=1
            elif changed=="lag":z[0]["chip_source_date"]=cal[-1]
            else:
                z[0]["rows"][0]["return"]=1
                z[0]["feature_sha256"]=c.d.v.a.digest(z[0]["rows"])
            with self.assertRaisesRegex(ValueError,"SYNTHETIC_GROUP_SCOPE"):
                c.scores_for(z,model_fixture()[1],cal[-1],cal[-2])

    def test_incomplete_write_no_marker(self):
        args=candidate()
        with TemporaryDirectory() as t:
            dest=Path(t)/"candidate"
            with patch.object(c.daily,"seal",side_effect=OSError("synthetic disk failure")):
                with self.assertRaises(OSError):c.publish(dest,b"a"*32,*args,None)
            self.assertTrue((dest/"technical.v51seed").is_file())
            self.assertFalse((dest/"report.json").exists())

    def test_wrong_key_and_no_overwrite(self):
        args=candidate()
        with TemporaryDirectory() as t:
            dest=Path(t)/"candidate"
            pin=c.publish(dest,b"a"*32,*args,None)
            with self.assertRaises(InvalidTag):c.reopen(dest,b"b"*32,pin)
            with self.assertRaises(FileExistsError):c.publish(dest,b"a"*32,*args,None)
            self.assertEqual(c.reopen(dest,b"a"*32,pin),args[:4])

    def test_ciphertext_tamper(self):
        args=candidate()
        with TemporaryDirectory() as t:
            dest=Path(t)/"candidate"
            pin=c.publish(dest,b"a"*32,*args,None)
            p=dest/"institutional.v51seed"
            raw=bytearray(p.read_bytes());raw[-1]^=1;p.write_bytes(raw)
            with self.assertRaisesRegex(ValueError,"CHECKPOINT_CIPHERTEXT_PIN"):
                c.reopen(dest,b"a"*32,pin)

    def test_marker_tamper(self):
        args=candidate()
        with TemporaryDirectory() as t:
            dest=Path(t)/"candidate"
            pin=c.publish(dest,b"a"*32,*args,None)
            p=dest/"report.json";p.write_bytes(p.read_bytes()+b" ")
            with self.assertRaises(ValueError):c.reopen(dest,b"a"*32,pin)

if __name__=="__main__":unittest.main()
