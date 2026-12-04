import unittest
from datetime import date,timedelta
from pathlib import Path
from unittest.mock import patch
from scripts import v110_sector_rotation_research as v

def f(direction="OUTPERFORM",positive=True,above=True,value=5):
    return {"relative_direction":direction,"positive_absolute_return":positive,"above_ma":above,
        "sector_return_percent":1 if positive else -1,"relative_return_percent":value}

def sample():
    cal=[(date(2022,1,1)+timedelta(days=j)).isoformat() for j in range(8)]
    labels=sorted(v.c.a.LABELS-v.EXCLUDED)[:12]
    rows=[{"date":d,"sector_label":k,"model_admitted":False,"historical_available_at":None,
        "windows":{w:f(value=i+j*(1 if i%2==0 else -1)) for w in v.WINDOWS}}
        for j,d in enumerate(cal) for i,k in enumerate(labels)]
    return cal,labels,rows

class Rotation(unittest.TestCase):
    def test_pin(self):
        self.assertRegex(v.PARENT_SHA,r"^[0-9a-f]{64}$")
        with patch.object(v.p,"read_bounded",return_value=b"{}"),self.assertRaisesRegex(ValueError,"V110C_PARENT_SHA"):
            v.gate(Path("."))
    def test_midrank_ties(self):
        values={str(i):i for i in range(10)}
        values["1"]=0
        ranks=v.ranks(values)
        self.assertEqual(ranks["0"],10)
        self.assertEqual(ranks["1"],10)
        self.assertEqual(ranks["9"],95)
        self.assertEqual(v.ranks({"a":1}),{})
    def test_states(self):
        lead=f();lag=f("UNDERPERFORM",False,False,-5)
        for x,y,s in ((lead,lead,"TREND_LEADER"),(f(positive=False),lead,"RELATIVE_DEFENSIVE"),
            (lag,lag,"TREND_LAGGARD"),(lead,lag,"SHORT_TERM_IMPROVEMENT"),
            (lag,lead,"SHORT_TERM_WEAKENING"),(None,lead,"INSUFFICIENT"),
            (f(above=False),lead,"MIXED")):
            self.assertEqual(v.state({"20":x,"60":y,"120":None}),s)
    def test_complete_peer_cohort(self):
        cal,labels,rows=sample()
        rows[0]["windows"]["120"]=None
        out=v.integrate(cal,rows)
        x=out[0]
        self.assertEqual(x["state"],"TREND_LEADER")
        self.assertEqual(x["peer_count"],11)
        self.assertIsNone(x["equal_weight_rank_score"])
        self.assertEqual(sum(r["equal_weight_rank_score"] is not None for r in out),95)
    def test_aggregate_exclusion(self):
        cal,labels,rows=sample()
        rows.append({**rows[0],"sector_label":"化學生技醫療類指數"})
        out=v.integrate(cal,rows)
        x=next(r for r in out if r["rank_excluded_aggregate"])
        self.assertEqual(x["peer_count"],12)
        self.assertIsNone(x["equal_weight_rank_score"])
    def test_prefix_and_change(self):
        cal,labels,rows=sample()
        out=v.integrate(cal,rows)
        self.assertEqual(out[:72],v.integrate(cal[:6],rows[:72]))
        self.assertTrue(all(r["rank_score_change_5_sessions"] is None for r in out[:60]))
        self.assertTrue(all(r["rank_score_change_5_sessions"] is not None for r in out[60:]))
        self.assertTrue(all(r["model_admitted"] is False for r in out))
    def test_changed_cohort_blocks_change(self):
        cal,labels,rows=sample()
        rows[24]["windows"]["120"]=None
        out=v.integrate(cal,rows)
        self.assertTrue(all(r["rank_score_change_5_sessions"] is None for r in out))
    def test_missing_session_blocks_change(self):
        cal,labels,rows=sample()
        out=v.integrate(cal,[r for r in rows if r["date"]!=cal[2]])
        self.assertTrue(all(r["rank_score_change_5_sessions"] is None for r in out))
    def test_duplicate_and_admission_rejected(self):
        cal,labels,rows=sample()
        with self.assertRaisesRegex(ValueError,"ROW_SCOPE"):v.integrate(cal,rows+[rows[0]])
        rows[0]["model_admitted"]=True
        with self.assertRaisesRegex(ValueError,"ROW_SCOPE"):v.integrate(cal,rows)
if __name__=="__main__":unittest.main()
