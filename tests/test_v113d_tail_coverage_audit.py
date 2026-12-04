from datetime import date,timedelta
import unittest
import numpy as np
from scripts import v113d_tail_coverage_audit as d

def fixture():
    cal=[(date(2026,1,1)+timedelta(days=i)).isoformat() for i in range(25)]
    bars={};chips={};tech={};joined={}
    available={m:set(cal) for m in d.MARKETS}
    available["twse"].remove(cal[22])
    for m in d.MARKETS:
        ids={str(2000+i) for i in range(12)}
        for s in ids:
            bars[m,s]=np.ones((25,3),dtype=int)
            z=np.ones((25,3))
            if m=="twse":z[22:]=np.nan
            chips[m,s]=z
        for i in range(21,25):
            tech[m,cal[i]]=ids.copy()
            joined[m,cal[i]]=ids.copy() if m=="tpex" or i<=22 else set()
    return cal,tech,joined,bars,chips,available

class TailAudit(unittest.TestCase):
    def test_exact_prior20_excludes_signal_date(self):
        cal,*_=fixture()
        self.assertEqual(d.dependencies(cal,24,set(cal)-{cal[4],cal[23],cal[24],cal[3]}),[cal[4],cal[23]])
        with self.assertRaises(ValueError):d.dependencies(cal,19,set(cal))

    def test_market_specific_gap_and_latest_common(self):
        args=fixture();cal=args[0]
        q=d.diagnose(*args,tail=4)
        self.assertEqual(len(q["tail_rows"]),8)
        self.assertEqual(q["latest_common_feature_date"],cal[22])
        self.assertEqual(q["recent_common_feature_dates"],2)
        self.assertEqual(q["latest"]["twse"]["latest_positive_price_date"],cal[-1])
        self.assertEqual(q["latest"]["twse"]["latest_technical_date"],cal[-1])
        self.assertEqual(q["latest"]["twse"]["latest_joined_cohort_date"],cal[22])
        self.assertEqual(q["latest"]["twse"]["missing_cache_dates_for_cutoff"],[cal[22]])
        self.assertEqual(q["latest"]["tpex"]["latest_joined_cohort_date"],cal[-1])
        self.assertEqual(q["missing_cache_dates_union"],{"twse":[cal[22]],"tpex":[]})

    def test_zero_volume_not_missing_price(self):
        args=fixture();cal,tech,joined,bars,chips,available=args
        bars["tpex","2000"][-1,2]=0
        q=d.diagnose(*args,tail=4)["latest"]["tpex"]["cutoff_rows"]
        self.assertEqual(q["positive_price_rows"],12)
        self.assertEqual(q["positive_volume_price_rows"],11)
        self.assertEqual(q["technical_rows"],12)

    def test_reject_join_drift_and_imputed_cache_window(self):
        args=fixture();cal,tech,joined,bars,chips,available=args
        joined["tpex",cal[-1]].remove("2000")
        with self.assertRaisesRegex(ValueError,"TAIL_JOIN_PARITY"):d.diagnose(*args,tail=4)
        joined["tpex",cal[-1]].add("2000")
        available["tpex"].remove(cal[23])
        with self.assertRaisesRegex(ValueError,"CACHE_WINDOW_PARITY"):d.diagnose(*args,tail=4)

    def test_no_valid_cohort_and_scope(self):
        cal,tech,joined,bars,chips,available=fixture()
        for z in chips.values():z[:]=np.nan
        for key in joined:joined[key]=set()
        q=d.diagnose(cal,tech,joined,bars,chips,available,tail=4)
        self.assertIsNone(q["latest_common_feature_date"])
        self.assertTrue(all(r["joined_status"]=="NO_USABLE_COHORT" for r in q["tail_rows"]))
        with self.assertRaises(ValueError):d.diagnose(cal,tech,joined,bars,chips,available,tail=6)

if __name__=="__main__":unittest.main()
