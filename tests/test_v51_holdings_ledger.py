import tempfile
import unittest
from pathlib import Path
from scripts.v51_holdings_ledger import Ledger
from scripts.v51_portfolio import parse_holdings,render_portfolio

class HoldingsLedger(unittest.TestCase):
    def test_immutable_roundtrip_and_reopen(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)
            a=Ledger(root,b"x"*32)
            self.assertEqual(a.latest(),([],0,None))
            rows=parse_holdings("2330 100 12345.67")
            self.assertEqual(a.save(rows),1)
            p=root/"v51-holdings-000001.v51seed"
            before=p.read_bytes()
            self.assertNotIn(b"12345.67",before)
            self.assertEqual(Ledger(root,b"x"*32).latest()[0],rows)
            second=parse_holdings("6488 10 9876")
            self.assertEqual(a.save(second),2)
            self.assertEqual(a.latest()[0],second)
            self.assertEqual(p.read_bytes(),before)

    def test_tamper_and_missing_parent_fail_closed(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)
            a=Ledger(root,b"x"*32)
            rows=parse_holdings("2330 1 100")
            a.save(rows)
            a.save(rows)
            p=root/"v51-holdings-000001.v51seed"
            raw=bytearray(p.read_bytes())
            raw[-1]^=1
            p.write_bytes(raw)
            with self.assertRaises(Exception):
                a.latest()
            p.unlink()
            with self.assertRaisesRegex(ValueError,"HOLDINGS_SEQUENCE"):
                a.save(rows)
            self.assertFalse((root/"v51-holdings-000003.v51seed").exists())

    def test_wrong_key_and_repository_guard(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)
            a=Ledger(root,b"x"*32)
            a.save(parse_holdings("2330 1 100"))
            with self.assertRaises(Exception):
                Ledger(root,b"y"*32).latest()
            (root/".git").mkdir()
            with self.assertRaisesRegex(ValueError,"HOLDINGS_ROOT"):
                Ledger(root,b"x"*32)

    def test_opt_in_controls(self):
        data={"signal_date":"2026-12-01","research_only":True,"trade_authorized":False,
              "model_release":"BLOCKED","prospective_holdout_started":False}
        self.assertNotIn(b"portfolio-save",render_portfolio(data,""))
        self.assertIn(b"portfolio-save",render_portfolio(data,"",ledger_enabled=True))
        self.assertIn(b"portfolio-saved",render_portfolio(data,"",ledger_enabled=True))
