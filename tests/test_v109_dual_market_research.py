import unittest
from datetime import date,timedelta
from pathlib import Path
from unittest.mock import patch
from scripts import v109_dual_market_research as v

def inputs(n=125):
    cal=[(date(2024,1,1)+timedelta(days=j)).isoformat() for j in range(n)]
    def row(m,day):
        return {"market":m,"date":day,"variants":{k:{"state":"BROAD_STRENGTH","model_admitted":False} for k in v.b.VARIANTS}}
    idx={day:(v.D(100+j),v.D(1000)) for j,day in enumerate(cal)}
    tw=v.c.integrate(cal,idx,[row("twse",day) for day in cal])
    otc={day:v.D(100+2*j) for j,day in enumerate(cal)}
    return cal,tw,otc,[row("tpex",day) for day in cal]

class DualMarket(unittest.TestCase):
    def test_parent_pin(self):
        self.assertRegex(v.PARENT_SHA,r"^[a-f0-9]{64}$")
        with patch.object(v.p,"read_bounded",return_value=b"{}"),self.assertRaisesRegex(ValueError,"V109D_PARENT_SHA"):
            v.gate(Path("."))
    def test_warmup(self):
        seq=[v.D(j) for j in range(1,122)]
        self.assertIsNone(v.price_metrics(seq[:20])["windows"]["20"])
        self.assertEqual(v.c.state(v.price_metrics(seq[:60])),"INSUFFICIENT")
        self.assertEqual(v.c.state(v.price_metrics(seq[:61])),"INDEX_ABOVE_BOTH")
        self.assertEqual(v.price_metrics(seq)["windows"]["120"]["return_percent"],12000)
    def test_missing_turnover(self):
        x=v.price_metrics([v.D(10)]*121)
        self.assertIsNone(x["turnover_twd"])
        self.assertIsNone(x["turnover_ratio_prior20"])
        self.assertEqual(v.c.state(x),"INDEX_MIXED")
    def test_invalid_price(self):
        for seq in ([],[v.D(0)],[v.D("NaN")],[1]):
            with self.assertRaisesRegex(ValueError,"INDEX_VALUE"):v.price_metrics(seq)
    def test_relative_ratio(self):
        tw=[v.D(100)]*20+[v.D(110)]
        tp=[v.D(200)]*20+[v.D(242)]
        x=v.relative(tw,tp)["20"]
        self.assertEqual(x,{"otc_relative_return_percent":10.0,"leader":"OTC"})
        self.assertEqual(v.relative(tp,tw)["20"]["leader"],"TAIEX")
        self.assertEqual(v.relative(tw,tw)["20"]["leader"],"TIE")
        self.assertIsNone(v.relative(tw,tp)["60"])
    def test_relative_scale_invariant(self):
        tw=[v.D(j) for j in range(100,221)]
        tp=[v.D(j) for j in range(200,321)]
        self.assertEqual(v.relative(tw,tp),v.relative([x*10 for x in tw],[x*5 for x in tp]))
    def test_joint(self):
        a="ALIGNED_STRENGTH";z="ALIGNED_WEAKNESS"
        for x,y,s in ((a,a,"BOTH_ALIGNED_STRENGTH"),(z,z,"BOTH_ALIGNED_WEAKNESS"),(a,z,"TWSE_STRENGTH_TPEX_WEAKNESS"),(z,a,"TPEX_STRENGTH_TWSE_WEAKNESS"),(a,"INSUFFICIENT","INSUFFICIENT"),(a,"MIXED","OTHER_MIXED")):
            self.assertEqual(v.joint(x,y),s)
    def test_prefix(self):
        cal,tw,tp,z=inputs()
        x=v.integrate(cal,tw,tp,z)
        self.assertEqual(x[:80],v.integrate(cal[:80],tw[:80],{d:tp[d] for d in cal[:80]},z[:80]))
        self.assertEqual(x[-1]["variants"]["raw"]["joint_state"],"BOTH_ALIGNED_STRENGTH")
        self.assertFalse(x[-1]["model_admitted"])
    def test_session_parity(self):
        cal,tw,tp,z=inputs()
        with self.assertRaisesRegex(ValueError,"SESSION_PARITY"):
            v.integrate(cal,tw,tp,{}) 
        with self.assertRaisesRegex(ValueError,"SESSION_PARITY"):
            v.integrate(cal,tw,tp,[{**z[0],"market":"twse"},*z[1:]])
    def test_taiex_metric_parity(self):
        cal,tw,tp,z=inputs()
        tw[-1]["index_metrics"]["windows"]["20"]["return_percent"]=99
        with self.assertRaisesRegex(ValueError,"TAIEX_METRIC_PARITY"):
            v.integrate(cal,tw,tp,z)
    def test_replay_parity(self):
        cal=["2024-06-03"]
        report={"status":"V109D_HISTORY_COMPLETE","http_request_attempts":0,"new_saved_months":0,"previous_saved_months":61,
            "saved_months":61,"matched_months":61,"remaining_months":0,"matched_reference_sessions":1,"cache_bytes":1,
            "status_counts":{"REFERENCE_MATCHED":61},"profiles":{"2024-06":{"fields":v.SCHEMA,"close_field":"收市"}},
            "closes":{cal[0]:"251.23"}}
        with patch.object(v.d,"batch",return_value=report):
            self.assertEqual(v.replay(Path("."),cal,report),{cal[0]:v.D("251.23")})
            with self.assertRaisesRegex(ValueError,"REPLAY_PARITY_CLOSES"):
                v.replay(Path("."),cal,{**report,"closes":{cal[0]:"251.24"}})

if __name__=="__main__":unittest.main()
