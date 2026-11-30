import unittest
from datetime import date,timedelta
import numpy as np
from scripts.v51_financial_overlay_research import patch,compare,FUND
from scripts.v51_financial_overlay_audit import Overlay,digest,ALLOWED
from scripts.v51_missing_aware_research import transform

class OverlayResearch(unittest.TestCase):
    def test_eps_admission_and_period(self):
        row={"fundamental_provenance":{"financial_quarter":"2025Q3"}}
        r={"market":"twse","stock_id":"2330","signal_date":"2025-11-28",
           "financial_quarter":"2025Q3","factor":FUND[1],"numeric_value":2.,
           "target_row_sha256":digest(row),"research_only":True,"approved_for_training":False,
           "approved_for_live_use":False,"trade_authorized":False}
        a=Overlay(allowed=ALLOWED|{FUND[1]})
        a.add({"rows":[r]},"eps")
        x=np.ones(9);x[4]=np.nan
        k=("twse","2330","2025-11-28")
        a.consume(k,row,x)
        self.assertEqual(a.accepted[k+(FUND[1],)],2.)
        b=Overlay(allowed=ALLOWED|{FUND[1]})
        b.add({"rows":[{**r,"financial_quarter":"2025Q2"}]},"eps")
        b.consume(k,row,x)
        self.assertFalse(b.accepted)
    def test_patch_preserves_keys_labels_and_pe(self):
        a=np.ones((2,23));a[0,16]=np.nan;a[0,18]=np.nan
        keys=(("twse","2330","2025-11-28"),("twse","2317","2025-11-28"))
        z,c=patch(keys,a,{keys[0]+(FUND[1],):2.})
        self.assertEqual(c[FUND[1]],1)
        self.assertEqual(z[0,22],0)
        self.assertEqual(z[0,24],1)
        np.testing.assert_array_equal(z[:,27:],a[:,21:])
        self.assertTrue(np.isnan(a[0,16]))
        with self.assertRaisesRegex(ValueError,"OVERLAY_OVERWRITE"):
            patch(keys,a,{keys[1]+(FUND[1],):2.})
    def test_same_cohort(self):
        rng=np.random.default_rng(19)
        d={}
        for i in range(0,150,5):
            x=rng.normal(size=(200,21));y=rng.normal(size=200)/20
            d[i]=np.column_stack((transform(x),y,y))
        cal=[(date(2024,1,1)+timedelta(days=i)).isoformat() for i in range(160)]
        r=compare({"original":d,"same":d},cal,100,150,5)
        self.assertEqual(r["scheduled_windows"],5)
        self.assertEqual(r["models"]["same"]["paired_net_delta"]["mean_delta"],0)
