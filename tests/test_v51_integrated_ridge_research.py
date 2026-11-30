import unittest
from io import BytesIO
import json
from datetime import date,timedelta
import numpy as np
from scripts.v51_integrated_ridge_research import stream_panel,fit,evaluate,cross_rank,label,Panel,FUND,CHIP

class Integrated(unittest.TestCase):
    def test_stream_and_duplicate(self):
        obj={"summary":{},"private_integrated_rows":[{"x":1},{"x":2}],"price_source_receipts":[{}]*39}
        raw=json.dumps(obj).encode()
        rows=[]
        s,n,h=stream_panel(BytesIO(raw),rows.append)
        self.assertEqual(rows,obj["private_integrated_rows"])
        self.assertEqual(n,len(raw))
        bad=raw.replace(b'"x": 1',b'"x": 1, "x": 2')
        with self.assertRaises(ValueError):
            stream_panel(BytesIO(bad),lambda x:None)
    def test_purge_and_shared_cohort(self):
        dates=[(date(2024,1,1)+timedelta(days=i)).isoformat() for i in range(160)]
        days={}
        for i in range(0,150,5):
            x=np.tile(np.arange(200)[:,None],(1,21)).astype(float)
            y=np.arange(200)/1000
            days[i]=np.column_stack((cross_rank(x),y,y))
        a=fit(days,100,20,list(range(21)))
        self.assertEqual(a[-2:],(3200,16))
        for i in range(80,150,5):
            days[i][:,21:]=-.9
        b=fit(days,100,20,list(range(21)))
        np.testing.assert_array_equal(a[2],b[2])
        days[100][-1,21]=np.nan
        r=evaluate(days,dates,100,150,5)
        self.assertEqual(r["scheduled_windows"],5)
        self.assertEqual({v["counts"]["selected_missing_labels"] for v in r["models"].values()},{1})
    def test_missing_label_and_ties(self):
        a=np.ones((25,3),dtype=np.int64)*100
        a[5,1]=110
        self.assertAlmostEqual(label(a,0,5),.1)
        a[10,0]=0
        self.assertTrue(np.isnan(label(a,0,20)))
        np.testing.assert_array_equal(cross_rank(np.ones((10,2))),np.zeros((10,2)))
    def test_centered_rank_across_cohort_sizes(self):
        for n in (1,2,10,100,1000):
            np.testing.assert_array_equal(cross_rank(np.ones((n,2))),np.zeros((n,2)))
            z=cross_rank(np.arange(n,dtype=float).reshape(-1,1))
            np.testing.assert_allclose(z.mean(axis=0),0,atol=1e-14)
            self.assertTrue(np.all(np.diff(z[:,0])>0))
            self.assertTrue(np.all(np.abs(z)<1))
    def test_midrank_ties_and_permutation(self):
        x=np.array([[1.,3.],[1.,2.],[3.,2.],[4.,1.]])
        z=cross_rank(x)
        np.testing.assert_array_equal(z[:,0],[-.5,-.5,.25,.75])
        np.testing.assert_array_equal(z[:,1],[.75,0,0,-.75])
        perm=[2,0,3,1]
        np.testing.assert_array_equal(cross_rank(x[perm]),z[perm])
    def test_rank_rejects_invalid_inputs(self):
        for x in (np.empty((0,2)),np.empty((2,0)),np.array([1,2]),
                  np.array([[np.nan]]),np.array([[np.inf]])):
            with self.assertRaisesRegex(ValueError,"RANK_INPUT"):
                cross_rank(x)
    def test_panel_missing_and_future_chip(self):
        dates=[(date(2024,1,1)+timedelta(days=i)).isoformat() for i in range(25)]
        p=Panel(dates)
        row={"market":"twse","stock_id":"2330","signal_date":dates[20],
             "approved_for_live_use":False,"approved_for_training":False,"trade_authorized":False,
             "fundamental_provenance":dict.fromkeys(("historical_publication_verified","historical_vintage_verified","signal_time_verified"),False),
             "fundamental_research_candidates":dict.fromkeys(FUND,1.),
             "institutional_research_candidate":dict.fromkeys(CHIP,1.),
             "institutional_source_dates":dates[1:21]}
        p.consume(row)
        self.assertEqual(len(p.rows),1)
        with self.assertRaises(ValueError):
            p.consume(row)
        p.consume({**row,"stock_id":"2317","institutional_source_dates":dates[2:22]})
        self.assertEqual(p.counts["unverified_chip_dates"],1)
        p.consume({**row,"stock_id":"2303","fundamental_research_candidates":dict.fromkeys(FUND,None)})
        self.assertEqual(p.counts["missing_extra_factor"],1)
