from decimal import Decimal as D
import http.client
from http.server import HTTPServer
import threading
import unittest
from urllib.parse import urlencode
from scripts.v51_portfolio import parse_holdings,parse_form,portfolio,render_portfolio
from scripts import v51_local_dashboard as ui

class Portfolio(unittest.TestCase):
    def fixture(self):
        return {"2330":{"raw_close":100.,"quote_name":"甲<乙"},"6488":{"raw_close":50.,"quote_name":"丙"}}

    def test_exact_valuation_and_concentration(self):
        r=portfolio(parse_holdings("2330 100 9000\n6488,200,12000"),self.fixture())
        self.assertEqual(r["total_value"],D(20000))
        self.assertEqual(r["total_pnl"],D(-1000))
        self.assertEqual(r["largest_weight"],D(".5"))
        self.assertEqual(r["hhi"],D(".5"))
        self.assertEqual(r["uniform_down10_pnl"],D(-2000))

    def test_missing_price_never_imputed(self):
        r=portfolio(parse_holdings("2330 100 9000\n9999 10 100"),self.fixture())
        self.assertEqual(r["missing"],1)
        self.assertEqual(r["known_value"],D(10000))
        for key in ("total_value","total_pnl","return","hhi","largest_weight","uniform_down10_pnl"):
            self.assertIsNone(r[key])

    def test_invalid_inputs(self):
        for s in ("","2330 0 10","2330 1 0","2330 1 NaN","2330 1 1e3","2330 1 10\n2330 2 20","1589 1 10","1808 1 10","2330 1.5 10"):
            with self.assertRaises(ValueError):
                parse_holdings(s)
        with self.assertRaises(ValueError):
            parse_form(b"holdings=x&extra=y")

    def test_loopback_post_security_and_escaped_results(self):
        data={"stock_details":self.fixture(),"signal_date":"2026-12-01","research_only":True,
              "trade_authorized":False,"model_release":"BLOCKED","prospective_holdout_started":False}
        with HTTPServer(("127.0.0.1",0),ui.handler(b"home","abc",data)) as srv:
            th=threading.Thread(target=srv.serve_forever,daemon=True)
            th.start()
            host="127.0.0.1:"+str(srv.server_port)
            def post(path,origin):
                c=http.client.HTTPConnection("127.0.0.1",srv.server_port,timeout=5)
                try:
                    c.request("POST",path,urlencode({"holdings":"2330 100 9000"}),
                              {"Content-Type":"application/x-www-form-urlencoded","Origin":origin})
                    resp=c.getresponse()
                    return resp.status,resp.read().decode(),resp.getheader("Cache-Control")
                finally:
                    c.close()
            try:
                self.assertEqual(post("/bad?portfolio","http://"+host)[0],404)
                self.assertEqual(post("/abc?portfolio","https://other.example")[0],403)
                status,html,cache=post("/abc?portfolio","http://"+host)
                self.assertEqual(status,200)
                self.assertEqual(cache,"no-store")
                self.assertIn("甲&lt;乙",html)
                self.assertIn("10,000.00",html)
                self.assertIn("1,000.00",html)
            finally:
                srv.shutdown()
                th.join(timeout=5)
