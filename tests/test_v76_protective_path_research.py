import unittest
import numpy as np
from scripts.v76_protective_path_research import simulate,assess,examine,summarize,ARMS

def bar(o=100,hi=103,lo=98,c=101,v=100):
    return (o,hi,lo,c,v)

def path(b=None):
    return [bar() if b is None else b]+[bar() for _ in range(4)]

class ProtectivePath(unittest.TestCase):
    def test_expiry(self):
        r=simulate(path(),"expiry")
        self.assertAlmostEqual(r[0],.01)
        self.assertEqual(r[1:],("EXPIRY",5))
    def test_entry_day_stop(self):
        self.assertEqual(simulate(path(bar(lo=94)),"stop_only"),(-.05,"STOP_TOUCH",1))
    def test_entry_day_target(self):
        self.assertEqual(simulate(path(bar(hi=111)),"target_only"),(.1,"TARGET_TOUCH",1))
    def test_both_touched(self):
        p=path(bar(hi=111,lo=94))
        self.assertEqual(simulate(p,"stop_target_adverse"),(-.05,"BOTH_STOP_FIRST",1))
        self.assertEqual(simulate(p,"stop_target_favorable"),(.1,"BOTH_TARGET_FIRST",1))
    def test_gap_stop(self):
        p=path()
        p[1]=bar(90,94,88,92)
        r=simulate(p,"stop_target_adverse")
        self.assertAlmostEqual(r[0],-.1)
        self.assertEqual(r[1:],("STOP_OPEN_GAP",2))
    def test_gap_target(self):
        p=path()
        p[1]=bar(120,125,117,122)
        r=simulate(p,"stop_target_adverse")
        self.assertAlmostEqual(r[0],.2)
        self.assertEqual(r[1:],("TARGET_OPEN_GAP",2))
    def test_first_trigger(self):
        p=path(bar(lo=94))
        p[1]=bar(120,125,117,122)
        self.assertEqual(simulate(p,"stop_target_favorable"),(-.05,"STOP_TOUCH",1))
    def test_missing_even_after_early_exit(self):
        p=path(bar(lo=94))
        p[-1]=None
        self.assertEqual(assess(p,False,np.nan),("MISSING_PATH",None))
    def test_action_quarantine(self):
        self.assertEqual(assess(path(),True,.01),("OBSERVED_ACTION",None))
    def test_zero_volume(self):
        self.assertEqual(assess(path(bar(v=0)),False,np.nan),("MISSING_PATH",None))
    def test_label_parity(self):
        with self.assertRaisesRegex(ValueError,"RAW_LABEL_PARITY"):
            assess(path(),False,.5)
        with self.assertRaisesRegex(ValueError,"RAW_LABEL_AVAILABILITY"):
            assess(path(),False,np.nan)
    def test_same_denominator(self):
        dates=[str(i) for i in range(5)]
        bars={("twse","2330",d):b for d,b in zip(dates,path(bar(hi=111,lo=94)))}
        row=examine([(("twse","2330"),.01),(("tpex","3290"),np.nan)],bars,{},dates)
        out=summarize([row])
        self.assertEqual(out["path_classifications"],{"COMPLETE_NO_OBSERVED_ACTION":1,"MISSING_PATH":1})
        for a in ARMS:
            self.assertEqual(out["arms"][a]["stats"]["10"]["selected"],2)
            self.assertEqual(out["arms"][a]["stats"]["10"]["known"],1)
        self.assertLess(out["arms"]["stop_target_adverse"]["stats"]["10"]["known_only_mean_net"],
                        out["arms"]["stop_target_favorable"]["stats"]["10"]["known_only_mean_net"])
    def test_empty(self):
        r=summarize([examine([],{}, {},[str(i) for i in range(5)])])
        self.assertIsNone(r["arms"]["expiry"]["mean_holding_sessions"])
        self.assertEqual(r["arms"]["expiry"]["stats"]["10"]["selected"],0)

if __name__=="__main__":
    unittest.main()
