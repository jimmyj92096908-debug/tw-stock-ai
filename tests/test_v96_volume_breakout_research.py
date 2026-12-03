import unittest
from scripts import v96_volume_breakout_research as v
from tests.test_v95_wave_structure_research import bars

def sample():
    a=bars([90,80,90,100,94,88,95,104,106])
    for r,n in zip(a,[100,100,300,200,80,70,100,400,110],strict=True):
        r["volume"]=n
    return a

def evidence(a):
    return v.evidence(a,left=1,right=1,lookback=3)

class VolumeBreakout(unittest.TestCase):
    def test_equal_volume(self):
        r=evidence(sample()[:8])
        self.assertEqual(r["status"],"VOLUME_CONFIRMED_BREAKOUT_CANDIDATE")
        self.assertEqual(r["impulse_reference_date"],"2024-01-03")
        self.assertEqual(r["impulse_reference_volume"],"300")
        self.assertTrue(r["equal_volume_confirmed"])
        self.assertTrue(r["pullback_contraction"])
    def test_prior_mean_excludes_current(self):
        r=evidence(sample()[:8])
        self.assertEqual(r["prior_mean_volume"],"83.33333333333333333333333333333333")
        self.assertEqual(r["current_volume"],"400")
    def test_weak_breakout(self):
        a=sample()[:8]
        a[-1]["volume"]=100
        self.assertEqual(evidence(a)["status"],"BREAKOUT_VOLUME_NOT_CONFIRMED")
    def test_missing_reference(self):
        a=sample()[:8]
        a[2]["volume"]=None
        r=evidence(a)
        self.assertIsNone(r["equal_volume_ratio"])
        self.assertEqual(r["status"],"INSUFFICIENT_VOLUME_EVIDENCE")
    def test_zero_reference(self):
        a=sample()[:8]
        a[2]["volume"]=a[3]["volume"]=0
        self.assertIsNone(evidence(a)["equal_volume_ratio"])
    def test_missing_prior_average(self):
        a=sample()[:8]
        a[5]["volume"]=None
        self.assertIsNone(evidence(a)["relative_volume"])
    def test_bad_volume(self):
        for val in (-1,True,"NaN","Infinity",1.5):
            a=sample()[:8]
            a[-1]["volume"]=val
            with self.assertRaisesRegex(ValueError,"VOLUME"):
                evidence(a)
    def test_no_repeated_breakout(self):
        self.assertEqual(evidence(sample())["status"],"NOT_FRESH_BREAKOUT")
    def test_bearish_volume_warning(self):
        a=sample()[:8]
        a[-1].update(open=105,high=106)
        r=evidence(a)
        self.assertTrue(r["high_volume_bearish"])
        self.assertEqual(r["status"],"BREAKOUT_VOLUME_NOT_CONFIRMED")
    def test_followthrough_frozen_breakout(self):
        a=sample()
        r=v.followthrough(a,"2024-01-08",left=1,right=1,lookback=3)
        self.assertEqual(r["original_volume_status"],"VOLUME_CONFIRMED_BREAKOUT_CANDIDATE")
        self.assertFalse(r["failed_breakout_seen"])
        self.assertEqual(len(r["sessions"]),1)
        a[-1].update(open=99,close=99,high=100,low=98)
        r=v.followthrough(a,"2024-01-08",left=1,right=1,lookback=3)
        self.assertTrue(r["failed_breakout_seen"])
    def test_reject_nonbreakout_date(self):
        with self.assertRaisesRegex(ValueError,"NOT_ORIGINAL_BREAKOUT"):
            v.followthrough(sample(),"2024-01-07",left=1,right=1,lookback=3)
    def test_empty_and_invalid_lookback(self):
        self.assertEqual(evidence([])["status"],"INSUFFICIENT_VOLUME_EVIDENCE")
        with self.assertRaisesRegex(ValueError,"VOLUME_LOOKBACK"):
            v.evidence(sample(),lookback=0)

if __name__=="__main__":
    unittest.main()
