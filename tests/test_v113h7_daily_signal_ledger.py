import unittest
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from scripts import v113h7_daily_signal_ledger as z
from tests.test_v113f1_checkpoint_resume import fixture
from tests.test_v113d6_post_cutoff_research_inference import fixture as models_fixture

class Signals(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cal,rec,chip,queue,template,_,_=fixture()
        state=(cal,rec,chip,queue);models=models_fixture()[1]
        cls.days=z.h.c.schedule()[:6];cls.inputs={}
        for i,day in enumerate(cls.days):
            source=z.h.c.synthetic_source(template,day,i)
            state,groups,scores,_=z.h.transition(state,source,models,day,minimum=1)
            cls.inputs[day]=(groups,scores,source)

    def replay(self,n,mutate=None):
        windows=[];books=[];sources={}
        for day in self.days[:n]:
            groups,scores,source=deepcopy(self.inputs[day])
            if mutate:mutate(day,source)
            sources[day]=source
            windows,books=z.step(windows,books,groups,scores,sources,day)
        return windows,books

    def test_signal_registration_no_same_day_price_read(self):
        day=self.days[0];groups,scores,_=self.inputs[day]
        windows,books=z.step([],[],groups,scores,{day:{"must_not_read":True}},day)
        self.assertEqual(len(windows),4)
        self.assertEqual(sum(w["selection_count"] for w in windows),12)
        self.assertTrue(all(not w["primary_stride_arm"] for w in windows))
        self.assertTrue(all(not b["quote_nav_curve"] and b["entry_date_candidate"] is None for b in books))
        self.assertTrue(all(r["hypothetical_quantity"] is None for b in books for r in b["rows"]))

    def test_next_day_entries_and_frozen_selection(self):
        first,old=self.replay(1)
        windows,books=self.replay(2)
        self.assertEqual(windows[:4],first)
        self.assertEqual(len(windows),8)
        self.assertEqual(sum(w["selection_count"] for w in windows),24)
        self.assertTrue(all(b["entry_date_candidate"]==self.days[1] for b in books[:4]))
        self.assertTrue(all(len(b["quote_nav_curve"])==1 for b in books[:4]))
        self.assertTrue(all(b["entry_date_candidate"] is None for b in books[4:]))
        self.assertTrue(all(b["entry_date_candidate"] is None for b in old))

    def test_six_days_and_exact_endpoint(self):
        windows,books=self.replay(6)
        self.assertEqual((len(windows),len(books)),(24,24))
        self.assertEqual(sum(w["selection_count"] for w in windows),72)
        self.assertEqual(sum(b["endpoint_date_candidate"]==self.days[5] for b in books),2)
        self.assertTrue(all(b["endpoint_date_candidate"] is None for b in books if b["horizon"]==20))
        self.assertTrue(all(not b["settled"] and b["net_return"] is None and b["actual_fills"]==0 for b in books))
        book=books[0]
        self.assertTrue(book["quote_liquidation_complete"])
        self.assertEqual(book["hypothetical_final_equity_cents"],book["initial_cents"]+
            sum(r["hypothetical_closed_pnl_cents"] for r in book["rows"]))

    def test_gap_sticky_and_endpoint_immutable(self):
        first,_=self.replay(1)
        key=("twse",first[0]["selected"][0]["stock_id"])
        def mutate(day,source):
            if day==self.days[2]:source["affected"].add(key)
        windows,books=self.replay(6,mutate)
        self.assertFalse(books[0]["quote_liquidation_complete"])
        self.assertIsNone(books[0]["hypothetical_net_return"])
        self.assertTrue(all(m["market_value_cents"] is None for m in books[0]["rows"][0]["marks"][1:]))
        later=z.h.c.schedule()[:7]
        self.assertEqual(z.append_window(windows[0],books[0],{later[-1]:{"must_not_read":True}},later),books[0])

    def test_rank_tampering_and_missing_date_rejected(self):
        day=self.days[0];groups,scores,source=deepcopy(self.inputs[day])
        scores[0]["scores"]["5"][0]["rank"]=2
        with self.assertRaisesRegex(ValueError,"SIGNAL_RANK"):z.select(groups,scores,day)
        groups,scores,source=self.inputs[self.days[1]]
        with self.assertRaisesRegex(ValueError,"DAILY_SCOPE"):
            z.step([],[],groups,scores,{self.days[1]:source},self.days[1])

    def test_persist_exact_or_refuse(self):
        with TemporaryDirectory() as t:
            p=Path(t)/"report.json";obj={"complete":True}
            pin=z.persist(p,obj)
            self.assertEqual(z.persist(p,obj),pin)
            with self.assertRaisesRegex(ValueError,"SIGNAL_LEDGER_DRIFT"):
                z.persist(p,{"complete":False})
            self.assertEqual(z.o.read(p),obj)

    def test_persist_reparse_rejected_without_overwrite(self):
        with TemporaryDirectory() as t:
            p=Path(t)/"report.json";p.write_bytes(b"keep")
            real=z.v.p._is_reparse
            with patch.object(z.v.p,"_is_reparse",side_effect=lambda q:True if q==p else real(q)):
                with self.assertRaisesRegex(ValueError,"REPORT_SCOPE"):z.persist(p,{"complete":True})
            self.assertEqual(p.read_bytes(),b"keep")

    def test_persist_existing_directory_rejected(self):
        with TemporaryDirectory() as t:
            p=Path(t)/"report.json";p.mkdir()
            with self.assertRaisesRegex(ValueError,"REPORT_SCOPE"):z.persist(p,{"complete":True})
            self.assertTrue(p.is_dir())

    def test_persist_new_file_and_size_limit(self):
        with TemporaryDirectory() as t:
            p=Path(t)/"report.json"
            with patch.object(z,"MAX_REPORT",1):
                with self.assertRaisesRegex(ValueError,"REPORT_SCOPE"):z.persist(p,{"complete":True})
            self.assertFalse(p.exists())
            pin=z.persist(p,{"complete":True})
            self.assertEqual(pin,z.f.file_sha(p))
            self.assertEqual(z.o.read(p),{"complete":True})

if __name__=="__main__":unittest.main()
