from copy import deepcopy
from datetime import date,timedelta
import unittest
from unittest.mock import patch
from scripts import v113d5_week_offline_feature_replay as a

def fixture():
    cal=[(date(2026,11,30)-timedelta(days=i)).isoformat() for i in range(20,-1,-1)]
    records=[];sums={};prices={("twse","quote"):{},("tpex","regular"):{},("tpex","full"):{}}
    for m,base in (("tpex",3000),("twse",2000)):
        for i in range(716):
            s=str(base+i);k=m,s
            bar={"market":m,"stock_id":s,"open":10.,"high":11.,"low":9.,"close":10.5,"volume":100}
            for p in (("twse","quote"),) if m=="twse" else (("tpex","regular"),("tpex","full")):
                prices[p][k]=bar.copy()
            records.append({"market":m,"stock_id":s,"scale":["1","1"],
                "adjusted":[[d,10.,11.,9.,10.5,100] for d in cal],
                "raw20":[[d,100000,105000,100] for d in cal[-20:]],"technical":[.1]*12})
            sums[k]=(20,40,-60)
    expected=[(r["market"],r["stock_id"],[.1]*12+[.01,.02,-.03]) for r in records]
    return records,sums,{"prices":prices,"affected":set()},cal,expected

class OfflineWeek(unittest.TestCase):
    def test_seed_join_uses_prior_20_sessions_and_exact_pin(self):
        records,sums,source,cal,expected=fixture()
        with patch.object(a.seed,"JOIN_PIN",a.daily.digest(expected)):
            t,c,j=a.seed_join(records,sums,source,cal)
        self.assertEqual(j,expected)
        self.assertEqual(len(t),1432)
        self.assertEqual(len(c),1432)

    def test_seed_quote_drift_fails(self):
        records,sums,source,cal,_=fixture()
        source["prices"]["tpex","full"]["tpex","3000"]["volume"]=101
        with self.assertRaisesRegex(ValueError,"SEED_QUOTE_DRIFT"):
            a.seed_join(records,sums,source,cal)

    def test_seed_action_and_join_drift_fail(self):
        records,sums,source,cal,_=fixture()
        source["affected"].add(("tpex","3000"))
        with self.assertRaisesRegex(ValueError,"SEED_ACTION_DRIFT"):
            a.seed_join(records,sums,source,cal)
        source["affected"].clear()
        with patch.object(a.seed,"JOIN_PIN","0"*64):
            with self.assertRaisesRegex(ValueError,"NOV30_JOIN_PIN"):
                a.seed_join(records,sums,source,cal)

    def test_group_market_separation_and_schema(self):
        records,sums,source,cal,expected=fixture()
        with patch.object(a.seed,"JOIN_PIN",a.daily.digest(expected)):
            t,c,j=a.seed_join(records,sums,source,cal)
        g=a.groups(a.DATES[0],"2026-11-27",t,c,j)
        self.assertEqual([r["market"] for r in g],["twse","tpex"])
        self.assertEqual([r["joined_feature_rows"] for r in g],[716,716])
        self.assertTrue(all(len(x["features"])==15 for r in g for x in r["rows"]))
        self.assertEqual(g[0]["feature_sha256"],a.v.a.digest(g[0]["rows"]))

    def test_skipping_session_rejected(self):
        with self.assertRaisesRegex(ValueError,"ADVANCE_DATE"):
            a.advance_one([],[],[],{},[a.DATES[0]],a.DATES[2])

if __name__=="__main__":unittest.main()
