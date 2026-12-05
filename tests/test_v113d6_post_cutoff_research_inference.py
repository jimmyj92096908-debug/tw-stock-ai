import unittest
from copy import deepcopy
import numpy as np
from scripts import v113d6_post_cutoff_research_inference as d

def fixture():
    rows=[{"stock_id":str(2000+i),"features":[float(i//2)]+[0.]*14} for i in range(20)]
    g={"market":"twse","date":d.DATES[0],"chip_source_date":d.LAGS[0],
       "joined_feature_rows":20,"technical_rows":21,"normalized_prior_chip_rows":22,
       "rows":rows,"feature_sha256":d.v.a.digest(rows)}
    p={"mean":[0.]*15,"scale":[1.]*15,"coefficients":[1.]+[0.]*14,"intercept":0.}
    return g,{5:p,20:p}

def score(g,models):
    return d.score_group(g,"twse",d.DATES[0],d.LAGS[0],20,21,22,g["feature_sha256"],models)

class PostCutoff(unittest.TestCase):
    def test_exact_numerical_parity_and_ties(self):
        g,models=fixture()
        ids=[r["stock_id"] for r in g["rows"]]
        x=[r["features"] for r in g["rows"]]
        reference=d.v.infer_cohort("twse",d.CUTOFF,ids,x,models)
        actual=score(g,models)
        for k in ("scores","ranked_matrix_sha256","feature_cohort_sha256","cohort_rows"):
            self.assertEqual(reference[k],actual[k])
        self.assertEqual([r["stock_id"] for r in actual["scores"]["5"][:2]],["2018","2019"])
        self.assertEqual(sum(r["research_top20"] for r in actual["scores"]["20"]),4)
        self.assertEqual(actual["date"],"2026-11-30")

    def test_reject_wrong_date_and_source(self):
        g,models=fixture()
        for day,lag in ((d.CUTOFF,d.LAGS[0]),("2026-12-07","2026-12-04"),
                        (d.DATES[0],d.DATES[0])):
            with self.assertRaisesRegex(ValueError,"POST_CUTOFF_SCOPE"):
                d.score_group(g,"twse",day,lag,20,21,22,g["feature_sha256"],models)
        g["chip_source_date"]=d.DATES[0]
        with self.assertRaisesRegex(ValueError,"GROUP_PIN"):
            score(g,models)

    def test_group_digest_and_count(self):
        g,models=fixture()
        g["rows"][0]["features"][0]=999.
        with self.assertRaisesRegex(ValueError,"GROUP_PIN"):
            score(g,models)
        g,models=fixture()
        g["technical_rows"]=19
        with self.assertRaisesRegex(ValueError,"GROUP_PIN"):
            score(g,models)

    def test_label_boolean_and_duplicate_rejected(self):
        for kind in ("label","bool","duplicate"):
            g,models=fixture()
            if kind=="label":g["rows"][0]["return"]=.1
            elif kind=="bool":g["rows"][0]["features"][0]=True
            else:g["rows"][0]["stock_id"]=g["rows"][1]["stock_id"]
            g["feature_sha256"]=d.v.a.digest(g["rows"])
            with self.assertRaisesRegex(ValueError,"COHORT_KEYS" if kind=="duplicate" else "ROW_SCHEMA"):
                score(g,models)

    def test_nonfinite_and_excluded_ids_rejected(self):
        g,models=fixture()
        ids=[r["stock_id"] for r in g["rows"]]
        x=np.asarray([r["features"] for r in g["rows"]])
        x[0,0]=np.nan
        with self.assertRaisesRegex(ValueError,"COHORT_VECTOR"):
            d.score_matrix(ids,x,models)
        x[0,0]=0.
        ids[0]="1589"
        with self.assertRaisesRegex(ValueError,"COHORT_KEYS"):
            d.score_matrix(ids,x,models)

if __name__=="__main__":unittest.main()
