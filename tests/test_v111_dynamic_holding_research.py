from datetime import date,timedelta
from decimal import Decimal
import unittest
from scripts import v111_dynamic_holding_research as h

CAL=[(date(2024,1,1)+timedelta(days=i)).isoformat() for i in range(240)]
I=179

def bar(d,o=100,hi=101,lo=99,c=100,vol=1000):
    return {"date":d,"open":str(o),"high":str(hi),"low":str(lo),"close":str(c),
        "volume":vol,"assumed_fillable":True}

def fixture():
    lookup={d:bar(d) for d in CAL}
    setup={"history":[lookup[d] for d in CAL[:180]],"stop":Decimal(90),"cap":Decimal(105)}
    return lookup,setup

def evaluate(lookup,setup,label=0.):
    rec=h.f.outcomes(CAL,I,lookup,setup,label)
    return rec,h.lifecycle(CAL,I,lookup,setup,rec)

class DynamicHolding(unittest.TestCase):
    def test_no_forced_exit_and_day20_parity(self):
        lookup,setup=fixture()
        rec,z=evaluate(lookup,setup)
        for path in z.values():
            self.assertEqual(path["status"],"OPEN_CENSORED")
            self.assertEqual(path["observed_sessions"],60)
            self.assertTrue(path["held_beyond_day20"])
            self.assertIsNone(path["realized_net"])
            self.assertEqual(path["mark_to_market_gross"],0.)
        self.assertAlmostEqual(z["atr3_dynamic"]["day20_comparison_net"],rec["net"]["atr3_20"])

    def test_post20_gap_exit(self):
        lookup,setup=fixture()
        lookup[CAL[210]]=bar(CAL[210],85,86,84,85)
        rec,z=evaluate(lookup,setup)
        for path in z.values():
            self.assertEqual(path["status"],"EXITED_SCENARIO")
            self.assertEqual(path["holding_sessions"],31)
            self.assertEqual(path["exit_reason"],"STOP_OPEN_GAP")
            self.assertAlmostEqual(path["realized_net"],h.net(-.15))
            self.assertIsNone(path["mark_to_market_gross"])

    def test_missing_or_zero_volume_after_day20(self):
        for zero in (False,True):
            lookup,setup=fixture()
            if zero:lookup[CAL[205]]=bar(CAL[205],vol=0)
            else:del lookup[CAL[205]]
            rec,z=evaluate(lookup,setup)
            for path in z.values():
                self.assertEqual(path["status"],"UNKNOWN_MISSING_SESSION")
                self.assertEqual(path["unknown_date"],CAL[205])
                self.assertIsNone(path["realized_net"])
                self.assertIsNone(path["mark_to_market_gross"])
            lookup[CAL[203]]=bar(CAL[203],80,81,79,80)
            _,z=evaluate(lookup,setup)
            self.assertTrue(all(r["status"]=="EXITED_SCENARIO" for r in z.values()))

    def test_rejected_entry_stays_rejected(self):
        lookup,setup=fixture()
        lookup[CAL[180]]=bar(CAL[180],110,111,109,110)
        rec,z=evaluate(lookup,setup,float("nan"))
        self.assertEqual(rec["status"],"OPEN_REJECTED")
        for path in z.values():
            self.assertEqual(path["status"],"NO_ENTRY")
            self.assertIsNone(path["realized_net"])

    def test_replay_tamper_rejected(self):
        lookup,setup=fixture()
        rec=h.f.outcomes(CAL,I,lookup,setup,0.)
        rec["net"]["atr3_20"]+=.01
        with self.assertRaisesRegex(ValueError,"DAY20_REPLAY"):
            h.lifecycle(CAL,I,lookup,setup,rec)

    def test_common_mark_comparison_and_unknown_exclusion(self):
        lookup,setup=fixture()
        rec,z=evaluate(lookup,setup)
        one={"entry_status":rec["status"],"baseline_net":rec["net"],"policies":z}
        lookup[CAL[205]]=bar(CAL[205],vol=0)
        rec,z=evaluate(lookup,setup)
        two={"entry_status":rec["status"],"baseline_net":rec["net"],"policies":z}
        x=h.common_mark_comparison([one,two])
        self.assertEqual(x["entered_signals"],2)
        self.assertEqual(x["common_observed_signals"],1)
        self.assertEqual(x["excluded_unknown_signals"],1)
        self.assertEqual(x["hold20_net"]["signals"],1)
        self.assertAlmostEqual(x["paired_delta_vs_hold20"]["atr3_dynamic"]["mean"],0.)
        self.assertTrue(x["open_marks_are_not_realized"])
        y=h.describe([one,two])
        self.assertEqual(y["atr3_dynamic"]["realized_exit_count"],0)
        self.assertEqual(y["atr3_dynamic"]["open_at_cutoff_count"],1)
        self.assertEqual(y["atr3_dynamic"]["unknown_path_count"],1)

if __name__=="__main__":unittest.main()
