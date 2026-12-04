import unittest
from copy import deepcopy
from scripts import v113d3_tail_frozen_inference as d

def fixture():
    rows=[{"stock_id":str(2000+i),"features":[float(i)]+[0.]*14} for i in range(20)]
    pin=d.v.a.digest(rows)
    g={"market":"twse","date":"2026-11-27","chip_source_date":"2026-11-26",
        "joined_feature_rows":20,"technical_rows":21,"normalized_prior_chip_rows":22,
        "feature_sha256":pin,"rows":rows}
    p={"mean":[0.]*15,"scale":[1.]*15,"coefficients":[1.]+[0.]*14,"intercept":0.}
    return g,pin,{5:p,20:p}

def score(g,pin,models):
    return d.score_group(g,"twse","2026-11-27","2026-11-26",20,21,22,pin,models)

class TailInference(unittest.TestCase):
    def test_score_and_rank(self):
        g,pin,models=fixture()
        r=score(g,pin,models)
        self.assertEqual(r["source_feature_sha256"],pin)
        self.assertEqual(r["cohort_rows"],20)
        for rows in r["scores"].values():
            self.assertEqual(rows[0]["stock_id"],"2019")
            self.assertEqual(sum(x["research_top20"] for x in rows),4)

    def test_pin_and_source_date(self):
        g,pin,models=fixture()
        g["rows"][0]["features"][0]=99.
        with self.assertRaisesRegex(ValueError,"GROUP_PIN"):score(g,pin,models)
        g,pin,models=fixture();g["chip_source_date"]="2026-11-27"
        with self.assertRaisesRegex(ValueError,"GROUP_PIN"):score(g,pin,models)

    def test_label_and_boolean_rejected(self):
        for change in ("label","boolean"):
            g,pin,models=fixture()
            if change=="label":g["rows"][0]["label"]=.1
            else:g["rows"][0]["features"][0]=True
            pin=d.v.a.digest(g["rows"]);g["feature_sha256"]=pin
            with self.assertRaisesRegex(ValueError,"ROW_SCHEMA"):score(g,pin,models)

    def test_duplicate_rejected_even_with_matching_digest(self):
        g,pin,models=fixture()
        g["rows"][1]["stock_id"]=g["rows"][0]["stock_id"]
        pin=d.v.a.digest(g["rows"]);g["feature_sha256"]=pin
        with self.assertRaisesRegex(ValueError,"ROW_ORDER"):score(g,pin,models)

if __name__=="__main__":unittest.main()
