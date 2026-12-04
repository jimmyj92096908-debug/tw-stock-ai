import unittest
from datetime import date,timedelta
from decimal import Decimal as D
from scripts import v107_notice_price_event_study as v

CAL=[(date(2024,1,1)+timedelta(days=i)).isoformat() for i in range(160)]
ATT="ATTENTION_OBSERVED_LOOKBACK";ACT="SCHEDULED_DISPOSITION_CANDIDATE";POST="POST_SCHEDULE_OBSERVATION"

def row(i,state=ATT,market="twse",stock="2330"):
    return {"market":market,"stock_id":stock,"date":CAL[i],"state":state,
        "actual_trading_status":None,"historical_available_at":None,
        "historical_roster_verified":False,"model_admitted":False}

def prices():
    return {d:(100,110,90,100,1000) for d in CAL}

class NoticePriceStudy(unittest.TestCase):
    def test_episode_boundaries(self):
        a=list(v.episodes(CAL,[row(20),row(21),row(22,ACT),row(23,ACT),row(25,ACT),row(26,POST)]))
        self.assertEqual([(i,s) for _,i,s in a],[(20,ATT),(22,ACT),(25,ACT),(26,POST)])
    def test_market_issuer_separation(self):
        a=list(v.episodes(CAL,[row(20,market="tpex"),row(21,market="twse"),row(22,stock="2331")]))
        self.assertEqual(len(a),3)
    def test_order_and_admission(self):
        with self.assertRaisesRegex(ValueError,"SESSION_ORDER"):list(v.episodes(CAL,[row(20),row(20)]))
        with self.assertRaisesRegex(ValueError,"SESSION_ADMISSION"):list(v.episodes(CAL,[row(20)|{"model_admitted":True}]))
        with self.assertRaisesRegex(ValueError,"SESSION_IDENTITY"):list(v.episodes(CAL,[row(20,stock="1589")]))
    def test_return_mfe_mae(self):
        p=prices();p[CAL[25]]=(100,130,80,120,2000)
        s,x=v.metric(CAL,p,20,5,())
        self.assertEqual(s,"COMPLETE")
        self.assertEqual(x["raw_return"],D(".2"))
        self.assertEqual(x["mfe"],D(".3"))
        self.assertEqual(x["mae"],D("-.2"))
        self.assertTrue(x["future_high_exceeds_prior20_high"])
        self.assertEqual(x["future_mean_volume_over_prior20"],D("1.2"))
    def test_prior20_includes_anchor_not_future(self):
        p=prices();p[CAL[20]]=(100,150,90,100,1000);p[CAL[25]]=(100,140,90,130,1000)
        _,x=v.metric(CAL,p,20,5,())
        self.assertFalse(x["future_high_exceeds_prior20_high"])
    def test_missing_paths_not_shortened(self):
        p=prices();del p[CAL[10]]
        self.assertEqual(v.metric(CAL,p,20,5,())[0],"MISSING_HISTORY")
        p=prices();del p[CAL[23]]
        self.assertEqual(v.metric(CAL,p,20,5,())[0],"MISSING_OUTCOME")
    def test_censored(self):
        self.assertEqual(v.metric(CAL,prices(),18,5,())[0],"LEFT_CENSORED")
        self.assertEqual(v.metric(CAL,prices(),155,5,())[0],"RIGHT_CENSORED")
    def test_zero_volume_unknown(self):
        p={d:(100,110,90,100,0) for d in CAL}
        _,x=v.metric(CAL,p,20,5,())
        self.assertIsNone(x["future_mean_volume_over_prior20"])
    def test_action_path_and_partition(self):
        s=v.Study();s.issuer(CAL,("twse","2330"),[(20,ACT),(100,POST)],prices(),{CAL[24]})
        a=s.result()
        lookup={(x["cohort"],x["state"],x["horizon"]):x for x in a}
        self.assertEqual(lookup["observed_action_complete",ACT,5]["complete"],1)
        self.assertEqual(lookup["no_observed_action_complete",POST,5]["complete"],1)
        self.assertEqual(lookup["all",POST,60]["counts"]["RIGHT_CENSORED"],1)
    def test_disjoint_selected_before_outcome(self):
        s=v.Study();p=prices();del p[CAL[25]]
        s.issuer(CAL,("twse","2330"),[(20,ATT),(21,ACT),(100,POST)],p,())
        self.assertEqual(dict(s.disjoint),{ATT:1,POST:1})
        self.assertEqual(s.stats["disjoint60",ATT,5].counts["MISSING_OUTCOME"],1)
    def test_unmatched_issuer(self):
        s=v.Study();s.issuer(CAL,("twse","2330"),[(20,ACT)],None,())
        a=next(x for x in s.result() if x["cohort"]=="all" and x["horizon"]==5)
        self.assertEqual(a["counts"]["ISSUER_NOT_IN_SNAPSHOT"],1)
        self.assertIsNone(a["mean_raw_return"])
    def test_no_fill_or_cost_in_return(self):
        p=prices();p[CAL[25]]=(50,120,50,110,1000)
        _,x=v.metric(CAL,p,20,5,())
        self.assertEqual(x["raw_return"],D(".1"))
        self.assertNotIn("net_return",x)

if __name__=="__main__":unittest.main()
