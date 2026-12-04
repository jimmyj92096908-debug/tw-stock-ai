from datetime import date,timedelta
import unittest
import numpy as np
from scripts import v111_baseline_market_research as c

CAL=[(date(2022,1,1)+timedelta(days=i)).isoformat() for i in range(270)]

def contexts():
    rows=[]
    for i,d in enumerate(CAL):
        r={"date":d,"model_admitted":False,"historical_available_at":None}
        for m,key in c.MARKETS.items():
            r[key]={"windows":{w:None if i<int(w) else
                {"above_ma":i%2==0,"return_percent":float(i+int(w)+(m=="twse"))} for w in c.WINDOWS}}
        rows.append(r)
    return rows

def sample():
    days={}
    for i in range(1,len(CAL)):
        for j,m in enumerate(c.MARKETS):
            x=np.zeros((12,23))
            x[:,:15]=np.arange(12)[:,None]/12
            x[:,15:21]=i/100+j
            x[:,21]=np.arange(12)/100
            x[:,22]=np.arange(12)/200
            days[i,m]=x
    return days

class Baseline(unittest.TestCase):
    def test_market_context_warmup_and_separate_indices(self):
        raw=contexts();result=c.market_context(raw,CAL)
        self.assertNotIn(("twse",CAL[119]),result)
        self.assertEqual(result["twse",CAL[120]],[141.,1.,181.,1.,241.,1.])
        self.assertEqual(result["tpex",CAL[120]],[140.,1.,180.,1.,240.,1.])
        self.assertEqual({k:v for k,v in result.items() if k[1]<=CAL[130]},c.market_context(raw[:131],CAL[:131]))
        raw[120]["otc_metrics"]["windows"]["20"]["above_ma"]=1
        with self.assertRaisesRegex(ValueError,"MARKET_VALUE"):c.market_context(raw,CAL)

    def test_panel_conservation_and_lag(self):
        context=c.market_context(contexts(),CAL);p=c.Panel(CAL,context)
        for s in range(1000,1012):
            for i in (119,120):
                p.receive("twse",str(s),CAL[i],CAL[i-1],np.arange(15)+s,[.05,np.nan])
        days,r=p.finish({},pinned=False)
        self.assertEqual(r["twse"]["baseline_rows"],24)
        self.assertEqual(r["twse"]["market_missing_rows"],12)
        self.assertEqual(r["twse"]["matched_rows"],12)
        self.assertEqual(r["twse"]["finite_raw_label_20"],0)
        self.assertEqual(days[120,"twse"].shape,(12,23))
        self.assertAlmostEqual(days[120,"twse"][:,0].mean(),0.)
        with self.assertRaisesRegex(ValueError,"LAG_IDENTITY"):
            p.receive("twse","1589",CAL[121],CAL[120],np.zeros(15),[0,0])

    def test_split_maturity_and_nonoverlap(self):
        train,dates,schedule=c.split(sample(),140,270,20)
        self.assertEqual(max(dates),119)
        self.assertEqual(schedule,[140,161,182,203,224,245])
        self.assertTrue(all(i+20<140 for i in dates))
        self.assertTrue(all(i+20<270 for i in schedule))

    def test_comparison_and_missing_outcome(self):
        days=sample()
        days[140,"twse"][-1,21]=np.nan
        z=c.compare(days,CAL,140,270,5)
        self.assertEqual(z["model_fit_runs"],2)
        self.assertEqual(z["status"],"RETROSPECTIVE_COMPARISON_COMPLETE")
        for name in c.MODELS:
            w=z["models"][name]["windows"][0]
            self.assertEqual(w["missing_labels"],1)
            self.assertEqual(w["selected"],3)
            self.assertEqual(w["selected_known"],2)
            self.assertIsNone(w["complete_selected_mean_net"]["25"])
        self.assertEqual(z["last_training_exit"],CAL[139])
        self.assertEqual(z["models"]["base15"]["selected"],z["models"]["market21"]["selected"])

    def test_sample_gate_no_fit(self):
        z=c.compare(sample(),CAL,20,50,20)
        self.assertEqual(z["status"],"SAMPLE_GATE_BLOCKED")
        self.assertEqual(z["model_fit_runs"],0)

if __name__=="__main__":unittest.main()
