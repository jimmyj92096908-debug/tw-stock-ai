from datetime import date,timedelta
from decimal import Decimal
from unittest.mock import patch
import unittest
import numpy as np
from scripts import v111_breakout_model_bridge as f

CAL=[(date(2024,1,1)+timedelta(days=i)).isoformat() for i in range(200)]
I=179

def bar(day,o=100,h=102,l=98,c=100):
    return {"date":day,"open":str(o),"high":str(h),"low":str(l),"close":str(c),
        "volume":1000,"assumed_fillable":True}

def fixture():
    lookup={day:bar(day) for day in CAL}
    setup={"history":[lookup[day] for day in CAL[:180]],"stop":Decimal(90),"cap":Decimal(105)}
    return lookup,setup

class Bridge(unittest.TestCase):
    def test_screen_prefix_and_geometry(self):
        lookup,_=fixture()
        z={"status":"BREAKOUT_WATCH","trend":"BULLISH_ALIGNMENT",
            "volume_evidence":{"status":"VOLUME_CONFIRMED_BREAKOUT_CANDIDATE"},
            "structural_stop":"90","reward_risk_entry_cap":"107","breakout_chase_cap":"105"}
        with patch.object(f.pilot.wave,"analyze",return_value={"status":"BREAKOUT_CANDIDATE"}) as wave,patch.object(f.pilot.entry,"analyze",return_value=z) as entry:
            status,setup=f.screen(CAL,I,lookup)
            self.assertEqual(status,"BREAKOUT")
            self.assertEqual(setup["cap"],Decimal(105))
            self.assertEqual(len(setup["history"]),180)
            self.assertEqual(entry.call_args.args[0][-1]["date"],CAL[I])
            self.assertEqual(wave.call_args.args[0][-1]["date"],CAL[I])
            del lookup[CAL[10]]
            self.assertEqual(f.screen(CAL,I,lookup),("MISSING_HISTORY",None))

    def test_exit_scenarios_and_label_parity(self):
        lookup,setup=fixture()
        lookup[CAL[185]]=bar(CAL[185],100,102,88,100)
        z=f.outcomes(CAL,I,lookup,setup,0.)
        self.assertEqual(z["status"],"ASSUMED_ENTRY_COMPLETE")
        self.assertAlmostEqual(z["net"]["hold20"],float(f.c.net(0.,25)))
        self.assertAlmostEqual(z["net"]["structural_stop20"],float(f.c.net(-.1,25)))
        self.assertGreater(z["net"]["atr3_20"],z["net"]["structural_stop20"])
        with self.assertRaisesRegex(ValueError,"RAW_LABEL_PARITY"):
            f.outcomes(CAL,I,lookup,setup,.1)

    def test_rejected_open_and_missing_path(self):
        lookup,setup=fixture()
        lookup[CAL[180]]=bar(CAL[180],110,112,108,110)
        del lookup[CAL[199]]
        z=f.outcomes(CAL,I,lookup,setup,float("nan"))
        self.assertEqual(z["status"],"OPEN_REJECTED")
        self.assertEqual(z["net"],dict.fromkeys(f.ARMS,0.))
        lookup[CAL[180]]=bar(CAL[180])
        z=f.outcomes(CAL,I,lookup,setup,float("nan"))
        self.assertEqual(z["status"],"UNKNOWN_PATH")
        self.assertTrue(all(v is None for v in z["net"].values()))
        del lookup[CAL[180]]
        self.assertEqual(f.outcomes(CAL,I,lookup,setup,0.)["status"],"UNKNOWN_ENTRY")

    def test_ranking_does_not_replace_missing_or_rejected(self):
        items=[(str(1000+j),float(j),0.) for j in range(5)]
        found={}
        for s,score,_ in items:
            found[I,"twse",s]={"stock_id":s,"score":score,"screen":"BREAKOUT",
                "status":"UNKNOWN_PATH" if score==4 else "ASSUMED_ENTRY_COMPLETE",
                "net":dict.fromkeys(f.ARMS,None if score==4 else .1)}
        z=f.window_report(items,found,I,"twse")
        self.assertEqual(z["ranked_breakouts"]["signals"],1)
        self.assertFalse(z["ranked_breakouts"]["complete_signal_outcomes"])
        self.assertIsNone(z["ranked_breakouts"]["mean_net_per_signal"]["hold20"])
        self.assertEqual(z["ranked_breakouts"]["status_counts"],{"UNKNOWN_PATH":1})
        self.assertFalse(f.summarize([])["complete_signal_outcomes"])

    def test_key_panel_alignment(self):
        panel=f.KeyPanel(CAL,{("twse",CAL[I]):[0,1,0,1,0,1]},[CAL[I]])
        for j in range(10):
            panel.receive("twse",str(1000+j),CAL[I],CAL[I-1],np.arange(15)+j,[0.,0.])
        days,summary=panel.finish({},pinned=False)
        self.assertEqual(panel.keys[I,"twse"],[str(1000+j) for j in range(10)])
        self.assertEqual(len(days[I,"twse"]),10)

    def test_date_weighted_aggregation(self):
        rows=[]
        for day,market,value in (("a","twse",.1),("a","tpex",.3),("b","twse",-.2)):
            z=f.summarize([{"status":"ASSUMED_ENTRY_COMPLETE",
                "net":{"hold20":value,"structural_stop20":value+.01,"atr3_20":value-.01}}])
            rows.append({"date":day,"market":market,"all_breakouts":z,"ranked_breakouts":z})
        x=f.aggregate(rows)["all_breakouts"]
        self.assertEqual(x["complete_dates"],2)
        self.assertAlmostEqual(x["absolute"]["hold20"]["mean"],0.)
        self.assertAlmostEqual(x["delta_vs_hold20"]["atr3_20"]["mean"],-.01)

if __name__=="__main__":unittest.main()
