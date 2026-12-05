import unittest
from copy import deepcopy
from scripts import v113e_settlement_research_registry as e

def fixture(day=None):
    return {"market":"twse","date":day or e.d.DATES[0],"cohort_rows":20,
        "source_feature_sha256":"a"*64,
        "scores":{str(h):[{"stock_id":str(2000+i),"score":float(10-i//2),
            "rank":i+1,"research_top20":i<4} for i in range(20)] for h in (5,20)}}

class Registry(unittest.TestCase):
    def test_pending_and_primary(self):
        g=fixture()
        r=e.plan_window(g,5,e.d.DATES)
        self.assertEqual(r["selection_count"],4)
        self.assertEqual(r["entry_date_candidate"],"2026-12-01")
        self.assertIsNone(r["endpoint_date_candidate"])
        self.assertIsNone(r["net_return"])
        self.assertFalse(r["settled"])
        self.assertTrue(r["primary_stride_arm"])
        self.assertEqual(r["selected_sha256"],e.v.a.digest(r["selected"]))
        self.assertEqual(r["endpoint_session_offset"],5)

    def test_last_date_has_no_invented_session(self):
        r=e.plan_window(fixture(e.d.DATES[-1]),20,e.d.DATES)
        self.assertIsNone(r["entry_date_candidate"])
        self.assertIsNone(r["endpoint_date_candidate"])
        self.assertFalse(r["primary_stride_arm"])
        self.assertEqual(r["endpoint_session_offset"],20)

    def test_forged_selection_and_outcome_rejected(self):
        for changes in ({"research_top20":False},{"return":.5},{"rank":2},
                        {"score":True},{"stock_id":"1589"}):
            g=fixture();g["scores"]["5"][0].update(changes)
            with self.assertRaisesRegex(ValueError,"SCORE_SCHEMA"):
                e.plan_window(g,5,e.d.DATES)

    def test_tie_order_and_duplicate_rejected(self):
        for s in ("2001","2002"):
            g=fixture();g["scores"]["5"][0]["stock_id"]=s
            with self.assertRaisesRegex(ValueError,"SCORE_ORDER"):
                e.plan_window(g,5,e.d.DATES)
        g=fixture()
        g["scores"]["5"][0]["stock_id"]="2999"
        with self.assertRaisesRegex(ValueError,"SCORE_ORDER"):
            e.plan_window(g,5,e.d.DATES)

    def test_invalid_calendar_or_horizon(self):
        for days,h in ((e.d.DATES[:-1],5),(e.d.DATES,10),(e.d.DATES,True)):
            with self.assertRaisesRegex(ValueError,"PLAN_SCOPE"):
                e.plan_window(fixture(),h,days)

    def test_replay_change_blocks_before_registry(self):
        with self.assertRaisesRegex(ValueError,"EXACT_INFERENCE_REPLAY"):
            e.build({"score":1},{"score":2})

    def test_registry_counts(self):
        n=[20*0+int(x) for x in e.d.COUNTS]
        import math
        self.assertEqual(2*sum(math.ceil(x*.2) for x in n),2856)
        self.assertEqual(2*sum(math.ceil(x*.2) for x in n[:2]),576)

if __name__=="__main__":unittest.main()
