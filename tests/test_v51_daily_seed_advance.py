import tempfile
import unittest
from datetime import date,timedelta
from fractions import Fraction
from pathlib import Path
from scripts.v51_continuation_seed import compact,publish,readback,unpack
from scripts.v51_daily_increment_research import advance,pack_state,next_proof,build_rows,SIGNAL,LAG
from scripts.v51_raw_factor_snapshot import vectors
from scripts.v51_mops_daily_score import digest

class DailySeedAdvance(unittest.TestCase):
    def fixture(self):
        dates=[(date.fromisoformat(LAG)-timedelta(days=i)).isoformat() for i in range(239,-1,-1)]
        bars=[{"market":"twse","stock_id":"2330","trade_date":d,"open":10.,"high":12.,"low":9.,"close":11.,"volume":100} for d in dates]
        r=compact("twse","2330",Fraction(1),bars,[[d,100000,110000,100] for d in dates[-20:]],list(vectors(bars))[-1])
        b={"market":"twse","stock_id":"2330","open":11,"high":13,"low":10,"close":12,"volume":200}
        return dates,r,b
    def test_append_full_history_raw20_and_vector(self):
        dates,r,b=self.fixture()
        row,state=advance(r,b,dates,with_state=True)
        self.assertEqual(row,advance(r,b,dates))
        self.assertEqual(len(state["adjusted"]),241)
        self.assertEqual(state["adjusted"][:-1],r["adjusted"])
        self.assertEqual(state["raw20"],r["raw20"][1:]+[[SIGNAL,110000,120000,200]])
        self.assertEqual(len(r["adjusted"]),240)
        self.assertEqual(list(vectors(unpack(state,dates+[SIGNAL],expected_signal=SIGNAL)))[-1],row)
    def test_next_day_authenticated_seed_and_wrong_date(self):
        dates,r,b=self.fixture()
        row,state=advance(r,b,dates,with_state=True)
        proof=next_proof([row],[],{},[])
        with tempfile.TemporaryDirectory() as d:
            path=Path(d)/"next.v51seed"
            key=b"x"*32
            result=publish(path,key,dates+[SIGNAL],[pack_state(state)],proof,expected_signal=SIGNAL)
            self.assertEqual(result["technical_sha256"],digest([row]))
            self.assertEqual(readback(path,key,dates+[SIGNAL],proof,expected_signal=SIGNAL),result)
            with self.assertRaisesRegex(ValueError,"SEED_PROOF_DATE"):
                readback(path,key,dates+[SIGNAL],proof)
    def test_quarantine_does_not_reenter(self):
        dates,r,b=self.fixture()
        packed=[]
        rows,counts=build_rows([r],{}, {("twse","2330")},dates,packed=packed)
        self.assertEqual(rows,[])
        self.assertEqual(packed,[])
        self.assertEqual(counts["twse"]["observed_action_quarantined"],1)
    def test_pack_and_feature_digest_agree(self):
        dates,r,b=self.fixture()
        packed=[]
        rows,counts=build_rows([r],{("twse","quote"):{("twse","2330"):b}},set(),dates,packed=packed)
        self.assertEqual(len(rows),1)
        self.assertEqual(len(packed),1)
        self.assertEqual(rows[0],advance(r,b,dates))
        self.assertEqual(counts["twse"]["technical_vectors"],1)
