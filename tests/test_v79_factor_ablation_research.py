import unittest
from unittest.mock import patch
import numpy as np
from scripts.v79_factor_ablation_research import (
    VARIANTS,FULL,NAMES,evaluate,paired_delta,mean,summarize,equal_optional,SLIPS,
    training_reference,experiment,TRAINING_COUNTS,V60_SHA,FEATURE_SHA,TOTAL)
from scripts.v51_daily_chip_research import fit

def fixture():
    v=np.linspace(-.9,.9,20)
    x=np.column_stack([v,-v]+[np.zeros(20)]*13)
    return np.column_stack([x,v/10,-v/10])

def model(cols,sign=1):
    w=np.zeros(len(cols))
    w[0]=sign
    return np.zeros(len(cols)),np.ones(len(cols)),w,0.,1000,60

class FactorAblation(unittest.TestCase):
    def test_variants(self):
        self.assertEqual(len(VARIANTS),16)
        self.assertEqual(VARIANTS[FULL],list(range(15)))
        for i,n in enumerate(NAMES):
            self.assertEqual(VARIANTS["omit_"+n],[j for j in range(15) if j!=i])
    def test_full_score(self):
        r,i=evaluate(fixture(),5,model(VARIANTS[FULL]),VARIANTS[FULL])
        self.assertEqual(i.tolist(),[19,18,17,16])
        self.assertAlmostEqual(r["rank_ic"],1)
    def test_omitted_feature(self):
        cols=VARIANTS["omit_"+NAMES[0]]
        r,i=evaluate(fixture(),5,model(cols),cols)
        self.assertEqual(i.tolist(),[0,1,2,3])
        self.assertAlmostEqual(r["rank_ic"],-1)
    def test_horizon(self):
        r,_=evaluate(fixture(),20,model(VARIANTS[FULL]),VARIANTS[FULL])
        self.assertAlmostEqual(r["rank_ic"],-1)
    def test_missing_selection_preserved(self):
        a=fixture()
        a[-1,15]=np.nan
        r,i=evaluate(a,5,model(VARIANTS[FULL]),VARIANTS[FULL])
        self.assertEqual(i.tolist(),[19,18,17,16])
        self.assertEqual((r["stats"]["10"]["selected"],r["stats"]["10"]["known"],r["stats"]["10"]["missing"]),(4,3,1))
    def test_all_missing(self):
        a=fixture()
        a[:,15]=np.nan
        r,_=evaluate(a,5,model(VARIANTS[FULL]),VARIANTS[FULL])
        self.assertIsNone(r["rank_ic"])
        self.assertIsNone(paired_delta(r["stats"]["10"],r["stats"]["10"]))
    def test_stable_ties(self):
        r,i=evaluate(fixture(),5,model(VARIANTS[FULL],0),VARIANTS[FULL])
        self.assertEqual(i.tolist(),[0,1,2,3])
        self.assertIsNone(r["rank_ic"])
    def test_delta_direction(self):
        a={"selected":2,"known":2,"net_sum":.2}
        b={"selected":2,"known":1,"net_sum":.05}
        self.assertAlmostEqual(paired_delta(a,b),.05)
        with self.assertRaisesRegex(ValueError,"SELECTION_COUNT"):
            paired_delta(a,{**b,"selected":3})
    def test_mean(self):
        self.assertEqual(mean([None]),{"windows":0,"mean":None,"positive_fraction":None})
        self.assertEqual(mean([.1,-.1,None]),{"windows":2,"mean":0.,"positive_fraction":.5})
    def test_optional_parity(self):
        self.assertTrue(equal_optional(None,None))
        self.assertFalse(equal_optional(None,0.))
        self.assertTrue(equal_optional(.1,.1))
        self.assertFalse(equal_optional(.1,.2))
    def test_summary(self):
        a=fixture()
        name="omit_"+NAMES[0]
        x,i=evaluate(a,5,model(VARIANTS[FULL]),VARIANTS[FULL])
        y,j=evaluate(a,5,model(VARIANTS[name]),VARIANTS[name])
        r={"variants":{FULL:{**x,"overlap_with_full_fraction":1.},name:{**y,"overlap_with_full_fraction":0.}}}
        o=summarize([r],name)
        self.assertAlmostEqual(o["full_minus_variant_rank_ic"]["mean"],2.)
        self.assertEqual(o["selection_overlap_fraction"]["mean"],0.)
        for s in SLIPS:
            self.assertGreater(o["full_minus_variant_mean_net"][str(s)]["mean"],0.)
    def test_maturity_and_shared_sample(self):
        days={i:fixture() for i in range(80)}
        days[75][:,15]=.49
        a=fit(days,80,5,VARIANTS[FULL])
        b=fit(days,80,5,VARIANTS["omit_"+NAMES[0]])
        self.assertEqual(a[-2:],(1500,75))
        self.assertEqual(a[-2:],b[-2:])
        self.assertAlmostEqual(a[3],0.,places=12)
        self.assertAlmostEqual(a[3],b[3],places=12)

    def reference(self):
        return {"status":"V68_PARTIAL_POSITION_RESEARCH_COMPLETE",
                "parent_sha256":V60_SHA,"research_rows":TOTAL,"research_dates":810,
                "keyed_feature_sha256":FEATURE_SHA,"approved_training_rows":0,
                "approved_total_return_rows":0,"model_release":"BLOCKED","trade_authorized":False,
                "results":[{"horizon":h,"training_rows":n,"training_dates":d}
                           for h,(n,d) in TRAINING_COUNTS.items()]}

    def test_v68_reference_binding(self):
        self.assertEqual(training_reference(self.reference(),"abc",
                         {"v68_local_report_sha256":"abc"}),TRAINING_COUNTS)

    def test_v68_reference_drift(self):
        with self.assertRaisesRegex(ValueError,"V68_PARENT_HASH"):
            training_reference(self.reference(),"abc",{"v68_local_report_sha256":"def"})
        p=self.reference()
        p["results"][0]["training_rows"]+=1
        with self.assertRaisesRegex(ValueError,"V68_TRAINING_COUNTS"):
            training_reference(p,"abc",{"v68_local_report_sha256":"abc"})

    def test_experiment_with_actual_v69_schema(self):
        # V69 results deliberately omit training_rows and training_dates.
        a=fixture()
        days={0:a,6:a}
        calendar=[f"2025-01-{i+1:02d}" for i in range(6)]+[f"2026-01-{i+1:02d}" for i in range(6)]
        full_model=model(VARIANTS[FULL])
        rec,_=evaluate(a,5,full_model,VARIANTS[FULL])
        p,b={},{}
        for yr,i in ((2025,0),(2026,6)):
            row={"signal_date":calendar[i],"exit_date":calendar[i+5],
                 "cohort_rows":20,"cohort_missing":0}
            p[yr,5]={"window_records":[row]}
            b[yr,5]={"window_records":[{**row,"rank_ic":{"technical_chip15":rec["rank_ic"]},
                       "groups":{"technical_chip15_top":rec["stats"]}}]}
        with patch("scripts.v79_factor_ablation_research.fit",side_effect=lambda days,start,h,cols:model(cols)), patch(
                "scripts.v79_factor_ablation_research.WINDOWS",{(2025,5):1,(2026,5):1}):
            out=experiment(days,calendar,p,b,5,0,6,{5:(1000,60)})
            self.assertEqual(len(out),2)
            self.assertEqual(out[0]["training_rows"],1000)
            self.assertEqual(len(out[0]["variants"]),16)
            with self.assertRaisesRegex(ValueError,"BASELINE_TRAINING"):
                experiment(days,calendar,p,b,5,0,6,{5:(999,60)})

if __name__=="__main__":
    unittest.main()
