from copy import deepcopy
from unittest.mock import patch
import unittest
import numpy as np
from scripts import v113c_frozen_inference_research as c

def parameters():
    return {h:{"mean":[0.]*15,"scale":[1.]*15,
        "coefficients":[1. if j==0 else 0. for j in range(15)],"intercept":0.}
        for h in (5,20)}

def cohort():
    ids=[str(2000+i) for i in range(20)]
    x=np.zeros((20,15));x[:,0]=np.arange(20)
    return ids,x

class Inference(unittest.TestCase):
    def test_order_independent_and_same_preprocessing(self):
        ids,x=cohort();models=parameters()
        r=c.infer_cohort("twse","2026-11-27",ids,x,models)
        self.assertEqual(r,c.infer_cohort("twse","2026-11-27",ids[::-1],x[::-1],models))
        for h in (5,20):
            rows=r["scores"][str(h)]
            self.assertEqual([z["stock_id"] for z in rows],ids[::-1])
            self.assertEqual(sum(z["research_top20"] for z in rows),4)
            expected=c.b.score_ranked(c.c.cross_rank(x),models[h])
            np.testing.assert_array_equal([z["score"] for z in rows],expected[::-1])
        self.assertTrue(r["historical_replay_only"])
        self.assertFalse(r["eligible_roster_verified"])

    def test_ties_and_constant_features(self):
        ids,x=cohort();x[:]=7
        r=c.infer_cohort("tpex","2026-11-27",ids[::-1],x,parameters())
        for rows in r["scores"].values():
            self.assertEqual([z["stock_id"] for z in rows],ids)
            self.assertTrue(all(z["score"]==0 for z in rows))

    def test_reject_invalid_identity_and_future(self):
        ids,x=cohort()
        for bad in (ids[:-1]+[ids[0]],ids[:-1]+["1589"],ids[:-1]+["1808"]):
            with self.assertRaises(ValueError):c.infer_cohort("twse","2026-11-27",bad,x,parameters())
        for m,day in (("other","2026-11-27"),("twse","2026-12-01"),("twse","20261127")):
            with self.assertRaises(ValueError):c.infer_cohort(m,day,ids,x,parameters())
        with self.assertRaises(ValueError):c.infer_cohort("twse","2026-11-27",ids[:9],x[:9],parameters())

    def test_reject_nonfinite_or_extra_labels(self):
        ids,x=cohort()
        for bad in (np.full((20,15),np.nan),np.zeros((20,16)),np.zeros((20,14))):
            with self.assertRaises(ValueError):c.infer_cohort("twse","2026-11-27",ids,bad,parameters())
        with self.assertRaises(ValueError):c.infer_cohort("twse","2026-11-27",ids,x,{5:parameters()[5]})

    def test_artifact_safety_and_parameter_pins(self):
        m=parameters()
        pins={h:c.a.digest(v) for h,v in m.items()}
        r={"status":"V113B_FROZEN_BASE15_RESEARCH_COMPLETE","protocol_sha256":c.b.PROTOCOL_SHA,
            "baseline_sha256":c.d.PARENT_SHA,"audit_sha256":c.a.AUDIT_SHA,"holding_sha256":c.a.HOLDING_SHA,
            "matched_matrix_sha256":c.d.MATRIX_SHA,"baseline_feature_sha256":c.c.FEATURE_SHA,
            "historical_research_rows":c.c.TOTAL,"training_cutoff":"2026-11-27",
            "feature_names":list(c.c.NAMES),"feature_schema_sha256":c.a.digest(list(c.c.NAMES)),
            "rank_preprocessing":"centered_midrank_within_market_date_before_label_filter",
            "model":"base15","ridge_lambda":2,"baseline_2026_windows_replayed":92,
            "research_only":True,"model_selected":False,"historical_availability_verified":False,
            "historical_roster_verified":False,"survivorship_bias_present":True,"raw_price_labels_only":True,
            "prospective_protocol_activated":False,"trade_authorized":False,"model_release":"BLOCKED",
            "models":[{"horizon":h,"training_rows":c.TRAIN_COUNTS[h],"last_training_exit":"2026-11-27",
                "roundtrip_exact":True,"roundtrip_probe_rows":1000,"parameters":v,"parameter_sha256":pins[h]}
                for h,v in m.items()]}
        for k in ("prospective_predictions","actual_predictions_issued","approved_training_rows",
                "approved_total_return_rows","production_neon_writes","line_messages_sent","orders_submitted"):r[k]=0
        with patch.object(c,"PARAM_PINS",pins):
            self.assertEqual(c.verify_artifact(r),m)
            for k,value in (("model_release","PASS"),("actual_predictions_issued",1),
                ("approved_training_rows",False),("research_only",False),("trade_authorized",True)):
                bad={**r,k:value}
                with self.assertRaises(ValueError):c.verify_artifact(bad)
            bad=deepcopy(r);bad["models"][0]["parameters"]["intercept"]=1.
            with self.assertRaisesRegex(ValueError,"PARAMETER_PIN"):c.verify_artifact(bad)

if __name__=="__main__":unittest.main()
