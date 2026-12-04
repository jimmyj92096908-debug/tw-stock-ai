from datetime import date,timedelta
from pathlib import Path
import json
import tempfile
import unittest
import numpy as np
from scripts import v113b_frozen_base15_research as b

def fixture():
    cal=[(date(2025,1,1)+timedelta(days=i)).isoformat() for i in range(100)]
    rng=np.random.default_rng(17)
    days={}
    for i in range(len(cal)):
        z=rng.normal(size=(20,23))
        z[:,:15]=b.c.cross_rank(z[:,:15])
        z[:,21:]=rng.normal(0,.03,size=(20,2))
        days[i,"twse"]=z
    return days,cal

class Freeze(unittest.TestCase):
    def test_cutoff_and_roundtrip(self):
        days,cal=fixture()
        for h in (5,20):
            r=b.fit_cutoff(days,cal,h,90)
            self.assertEqual(r["training_rows"],(91-h)*20)
            self.assertEqual(r["last_training_exit"],cal[90])
            self.assertEqual(r["last_training_signal"],cal[90-h])
            self.assertTrue(r["roundtrip_exact"])
            self.assertEqual(r["parameter_sha256"],b.a.digest(r["parameters"]))
            restored=b.score_ranked(days[90,"twse"][:,:15],json.loads(json.dumps(r["parameters"])))
            self.assertEqual(restored.shape,(20,))
            self.assertTrue(np.isfinite(restored).all())

    def test_future_outcomes_cannot_change_fit(self):
        days,cal=fixture()
        for h in (5,20):
            expected=b.fit_cutoff(days,cal,h,90)
            changed={k:v.copy() for k,v in days.items()}
            for (i,m),z in changed.items():
                if i+h>90:z[:,21+b.c.HORIZONS.index(h)]=999
            self.assertEqual(expected,b.fit_cutoff(changed,cal,h,90))

    def test_missing_label_excluded_after_rank(self):
        days,cal=fixture()
        r=b.fit_cutoff(days,cal,5,90)
        days[10,"twse"][0,21]=np.nan
        q=b.fit_cutoff(days,cal,5,90)
        self.assertEqual(q["training_rows"],r["training_rows"]-1)
        self.assertNotEqual(q["training_matrix_sha256"],r["training_matrix_sha256"])
        self.assertEqual(b.fit_cutoff(days,cal,20,90)["training_rows"],71*20)

    def test_validation(self):
        days,cal=fixture()
        r=b.fit_cutoff(days,cal,5,90)["parameters"]
        for key,value in (("scale",[0.]*15),("coefficients",[float("nan")]*15),
                ("mean",[0.]*14),("intercept",True)):
            with self.assertRaises(ValueError):b.decode_model({**r,key:value})
        for x in (np.zeros((2,14)),np.full((2,15),2.),np.full((2,15),np.nan)):
            with self.assertRaises(ValueError):b.score_ranked(x,r)
        with self.assertRaises(ValueError):b.fit_cutoff(days,cal,20,30)
        with self.assertRaises(ValueError):b.fit_cutoff(days,cal,True,90)

    def test_exclusive_save_and_parameter_hash(self):
        days,cal=fixture()
        obj={"models":[b.fit_cutoff(days,cal,5,90)]}
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/"test.json"
            sha=b.save_new(path,obj)
            self.assertEqual(sha,b.hashlib.sha256(path.read_bytes()).hexdigest())
            self.assertEqual(json.loads(path.read_bytes()),obj)
            with self.assertRaises(FileExistsError):b.save_new(path,obj)

if __name__=="__main__":unittest.main()
