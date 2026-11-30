import unittest
from datetime import date,timedelta
import numpy as np
from scripts.v51_missing_aware_research import transform,fit,evaluate,Inventory,FUND

class MissingAware(unittest.TestCase):
    def test_missing_rank_and_indicators(self):
        a=np.ones((4,21))
        a[:,15]=[1.,np.nan,3.,3.]
        a[:,16]=np.nan
        z=transform(a)
        self.assertEqual(z.shape,(4,27))
        np.testing.assert_allclose(z[:,15],[-2/3,0,1/3,1/3])
        np.testing.assert_array_equal(z[:,21],[0,1,0,0])
        np.testing.assert_array_equal(z[:,16],np.zeros(4))
        np.testing.assert_array_equal(z[:,22],np.ones(4))
        self.assertTrue(np.isnan(a[1,15]))
        a[0,0]=np.nan
        with self.assertRaises(ValueError):
            transform(a)
    def test_strict_purge_and_common_schedule(self):
        rng=np.random.default_rng(42)
        days={}
        for i in range(0,150,5):
            x=rng.normal(size=(200,21))
            x[0,15]=np.nan
            y=rng.normal(size=200)/20
            days[i]=np.column_stack((transform(x),y,y))
        a=fit(days,100,20,list(range(27)))
        self.assertEqual(a[-2:],(3200,16))
        for i in range(80,150,5):
            days[i][:,27:]=-.9
        b=fit(days,100,20,list(range(27)))
        np.testing.assert_array_equal(a[2],b[2])
        days[100][0,27]=np.nan
        cal=[(date(2024,1,1)+timedelta(days=i)).isoformat() for i in range(160)]
        r=evaluate(days,cal,100,150,5)
        self.assertEqual(r["scheduled_windows"],5)
        for m in r["models"].values():
            self.assertEqual(m["counts"]["prediction_rows"],1000)
            self.assertEqual(m["counts"]["missing_labels"],1)
            self.assertEqual(m["counts"]["complete_windows"],4)
    def test_audit_keeps_missing_but_rejects_future_chip(self):
        cal=[(date(2024,1,1)+timedelta(days=i)).isoformat() for i in range(25)]
        a=Inventory(cal)
        row={"fundamental_quality_status":dict.fromkeys(FUND,"MISSING"),"institutional_source_dates":cal[:20]}
        x=np.ones(9)
        x[3]=np.nan
        a.consume(("twse","2330",cal[20]),row,x)
        self.assertEqual(a.counts["eligible_with_missing_fundamental"],1)
        self.assertEqual(a.reasons[FUND[0]]["MISSING"],1)
        a.consume(("twse","2317",cal[20]),{**row,"institutional_source_dates":cal[5:25]},x)
        self.assertEqual(a.counts["unverified_chip_dates"],1)
        self.assertEqual(len(a.rows),1)
