import unittest
from scripts.v51_cash_return_scenario import CashPaths,CASH_TYPE
from tests.test_v51_raw_label_readiness import DAYS
from tests.test_v51_technical_research import row

def make(events,witnesses):
    a=CashPaths(DAYS,events,witnesses)
    for d in DAYS:
        a.price(row(d,m="tpex",s="3105",c=1000000))
    return a
def ev(i,t=CASH_TYPE):
    return ("tpex","3105",DAYS[i],t)
def witness(i):
    return ("tpex","3105",DAYS[i],"2","100","98")

class CashScenario(unittest.TestCase):
    def test_multiple_cash_and_entry_exclusion(self):
        a=make([ev(242),ev(244)],[witness(242),witness(244)])
        a.feature(["tpex","3105",DAYS[239],[]])
        a.feature(["tpex","3105",DAYS[241],[]])
        r=a.report({"tpex":2})
        self.assertEqual(r["cash_scenario_counts"]["tpex"]["5"]["strict_cash_scenario"],1)
        self.assertEqual(r["cash_scenario_counts"]["tpex"]["5"]["entry_day_event_excluded"],1)
        self.assertEqual(r["mean_scenario_increment_percentage_points_rounded_per_path_ppm"]["tpex"]["5"],4)
        self.assertEqual(r["distinct_witnesses_used"]["5"],2)
    def test_other_event_blocks_and_absence_not_approved(self):
        a=make([ev(242),ev(244,"RIGHTS_CANDIDATE")],[witness(242)])
        a.feature(["tpex","3105",DAYS[239],[]])
        a.feature(["tpex","3105",DAYS[250],[]])
        r=a.report({"tpex":2})
        self.assertEqual(r["cash_scenario_counts"]["tpex"]["5"]["unresolved_holding_event"],1)
        self.assertEqual(r["cash_scenario_counts"]["tpex"]["5"]["no_observed_event"],1)
        self.assertEqual(r["distinct_witnesses_used"]["5"],0)
    def test_witness_identity_and_arithmetic(self):
        with self.assertRaises(ValueError):
            CashPaths(DAYS,[],[witness(242)])
        with self.assertRaises(ValueError):
            CashPaths(DAYS,[ev(242)],[("tpex","3105",DAYS[242],"3","100","98")])
