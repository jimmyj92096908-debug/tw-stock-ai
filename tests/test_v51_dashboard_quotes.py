import unittest
from pathlib import Path
from unittest.mock import patch
from scripts.v51_dashboard_quotes import names,bind,enrich

class DashboardQuotes(unittest.TestCase):
    def test_name_fields_and_duplicates(self):
        t={"fields":["代號","名稱"],"data":[["2330","台積電"],["6488","環球晶"]]}
        self.assertEqual(names(t,"代號","名稱",{"2330"}),{"2330":"台積電"})
        with self.assertRaises(ValueError):
            names({**t,"data":t["data"]+[t["data"][0]]},"代號","名稱",{"2330"})
        with self.assertRaises(ValueError):
            names(t,"代號","名稱",{"9999"})

    def fixture(self):
        details={"2330":{"market":"twse","raw_open":10.,"raw_close":11.,"bars":[["2026-12-01",10.,12.,9.,11.,100]]},
                 "6488":{"market":"tpex","raw_open":10.,"raw_close":11.,"bars":[["2026-12-01",10.,12.,9.,11.,200]]}}
        b={"open":10.,"high":12.,"low":9.,"close":11.,"volume":100}
        prices={("twse","quote"):{("twse","2330"):b},("tpex","regular"):{("tpex","6488"):b},
                ("tpex","full"):{("tpex","6488"):{**b,"volume":200}}}
        return details,prices,{"2330":"台積電","6488":"環球晶"}

    def test_quote_binding_and_no_partial_mutation(self):
        d,p,n=self.fixture()
        with patch("scripts.v51_dashboard_quotes.read_quotes",return_value=(p,n)):
            enrich(d,Path("."),[],"2026-12-01")
        self.assertEqual(d["6488"]["quote_volume"],200)
        self.assertEqual(d["2330"]["quote_name"],"台積電")
        d,p,n=self.fixture()
        p["tpex","full"]["tpex","6488"]["volume"]=201
        with patch("scripts.v51_dashboard_quotes.read_quotes",return_value=(p,n)):
            with self.assertRaisesRegex(ValueError,"QUOTE_DISPLAY_PARITY"):
                enrich(d,Path("."),[],"2026-12-01")
        self.assertNotIn("quote_name",d["2330"])

    def test_source_roster_rejects_before_read(self):
        from scripts.v51_dashboard_quotes import read_quotes
        with patch("scripts.v51_dashboard_quotes.replay_saved") as read:
            with self.assertRaisesRegex(ValueError,"QUOTE_DISPLAY_RECEIPTS"):
                read_quotes(Path("."),[],"2026-12-01",{})
            read.assert_not_called()
