import unittest
from datetime import datetime, timezone
from unittest.mock import patch
import numpy as np
from scripts.v51_mops_daily_score import validate_manifest,validate_cohort,score_rows,CONTRACT,NAMES,instant

class DailyScore(unittest.TestCase):
    def setUp(self):
        self.freeze=instant("2026-12-01T02:21:41.665093+00:00")
        self.now=instant("2026-12-01T06:00:00+00:00")
        self.r={"status":"OWNER_COHORT_UNVERIFIED","feature_contract":CONTRACT,
                "signal_date":"2026-12-01","chip_reference_date":"2026-11-30",
                "observed_utc":"2026-12-01T05:45:00+00:00",
                "rows":[{"market":"twse" if i<5 else "tpex","stock_id":str(2000+i),"features":[float(i)]*15} for i in range(10)]}
    def test_bad_manifest(self):
        with self.assertRaisesRegex(ValueError,"OWNER_MANIFEST_DRIFT"):
            validate_manifest({})
    def test_time_gate(self):
        self.assertEqual(len(validate_cohort(self.r,self.freeze,self.now)),10)
        for now in ("2026-12-01T05:00:00+00:00","2026-12-02T06:00:00+00:00"):
            with self.assertRaisesRegex(ValueError,"COHORT_TIME_GATE"):
                validate_cohort(self.r,self.freeze,instant(now))
    def test_bad_rows(self):
        for change in ({"stock_id":"1589"},{"features":[float("nan")]*15},{"future_return":1},{"stock_id":"2001"}):
            with self.subTest(change=change):
                r={**self.r,"rows":[{**self.r["rows"][0],**change}]+self.r["rows"][1:]}
                with self.assertRaises(ValueError):
                    validate_cohort(r,self.freeze,self.now)
    def test_equal_scores_stable_and_no_outcome(self):
        rows=validate_cohort(self.r,self.freeze,self.now)
        with patch("scripts.v51_mops_daily_score.score_ranked",return_value=np.zeros(len(rows))):
            res=score_rows(dict.fromkeys(NAMES),rows)
        for r in res.values():
            self.assertEqual([(x["market"],x["stock_id"]) for x in r],[x[:2] for x in rows])
            self.assertEqual(sum(x["top20pct"] for x in r),2)
    def test_ranked_inputs(self):
        rows=validate_cohort(self.r,self.freeze,self.now)
        with patch("scripts.v51_mops_daily_score.score_ranked",side_effect=lambda m,x:x[:,0]) as score:
            r=score_rows(dict.fromkeys(NAMES),rows)
        self.assertEqual(r[NAMES[0]][0]["stock_id"],"2009")
        x=score.call_args.args[1]
        self.assertAlmostEqual(float(x[:,0].mean()),0)
