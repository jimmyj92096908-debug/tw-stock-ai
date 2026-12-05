import unittest
from datetime import datetime,timezone
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock,patch
from scripts import v113h5_dated_state_chain as h
from scripts import v113h5_calendar_source_intake as i
from tests.test_v113f1_checkpoint_resume import fixture
from tests.test_v113d6_post_cutoff_research_inference import fixture as models_fixture

class CalendarIntake(unittest.TestCase):
    def test_all_dates_and_previous_parser_parity(self):
        self.assertEqual(i.plan(h.c.ASOF),i.h.plan(h.c.ASOF))
        self.assertEqual(i.plan(h.r.DAY),i.h.plan(h.r.DAY))
        for day in h.c.schedule():
            jobs=i.plan(day)
            self.assertEqual(len(jobs),9)
            self.assertEqual({k[0] for k in jobs},{day})
            self.assertEqual(jobs[day,"twse","quote"][1]["date"],day.replace("-",""))
            self.assertEqual(jobs[day,"tpex","institutional"][1]["date"],"115/12/"+day[-2:])
        for day in ("2026-12-25","2026-12-12","2027-01-04"):
            with self.assertRaisesRegex(ValueError,"INTAKE_DATE_SCOPE"):i.plan(day)

    def test_later_date_capture_receipts_and_no_overwrite(self):
        day="2026-12-28";now=lambda:datetime(2026,12,28,12,tzinfo=timezone.utc)
        with TemporaryDirectory() as t:
            dest=Path(t)/"sources";fetch=Mock(return_value=b"{}");pause=Mock()
            rows,n=i.capture(dest,day,clock=now,fetcher=fetch,pause=pause,
                inspector=lambda k,b:{"status":"PARSED_DATED_QUOTE","rows":500})
            self.assertEqual((n,len(rows),fetch.call_count,pause.call_count),(9,9,9,8))
            for key in i.plan(day):
                rec=h.o.read(dest/("-".join(key)+".receipt.json"))
                self.assertEqual(i.read_receipt(dest,key,rec),b"{}")
            with self.assertRaises(FileExistsError):
                i.capture(dest,day,clock=now,fetcher=fetch)
            self.assertEqual(fetch.call_count,9)

    def test_early_and_closed_no_requests(self):
        with TemporaryDirectory() as t:
            fetch=Mock();dest=Path(t)/"sources"
            for day in ("2026-12-08","2026-12-25"):
                with self.assertRaises(ValueError):
                    i.capture(dest,day,clock=lambda:datetime(2026,12,7,12,tzinfo=timezone.utc),fetcher=fetch)
            fetch.assert_not_called();self.assertFalse(dest.exists())

    def test_bad_status_stops_and_keeps_body(self):
        now=lambda:datetime(2026,12,8,12,tzinfo=timezone.utc)
        with TemporaryDirectory() as t:
            dest=Path(t)/"sources";fetch=Mock(return_value=b"{}")
            rows,n=i.capture(dest,"2026-12-08",clock=now,fetcher=fetch,pause=lambda _:None,
                inspector=lambda k,b:{"status":"SOURCE_REVIEW"})
            self.assertEqual(n,1)
            self.assertEqual(fetch.call_count,1)
            self.assertEqual(rows[0]["status"],"SOURCE_REVIEW")
            self.assertEqual(len(list(dest.glob("*.response.json"))),1)
            self.assertTrue(all(z["status"]=="MISSING_OR_NOT_REQUESTED" for z in rows[1:]))

    def test_existing_stage_reused(self):
        now=lambda:datetime(2026,12,8,12,tzinfo=timezone.utc)
        with TemporaryDirectory() as t:
            work=Path(t);dest=work/"sources";dest.mkdir()
            h.o.write(dest/"report.json",{"stub":True})
            fetch=Mock()
            with patch.object(i,"load",return_value={"ok":True}) as load:
                pin,result=i.stage(work,"2026-12-08",now,fetcher=fetch)
            fetch.assert_not_called()
            load.assert_called_once_with(dest,pin,"2026-12-08",now())
            self.assertEqual(result,{"ok":True})

class DatedState(unittest.TestCase):
    def test_two_sessions_using_generalized_production_transition(self):
        cal,rec,chip,queue,template,_,_=fixture()
        models=models_fixture()[1];state=(cal,rec,chip,queue)
        secret=b"z"*32;parent=h.x.MARKER_SHA
        with TemporaryDirectory() as t:
            for j,day in enumerate(h.c.schedule()[:2]):
                source=h.c.synthetic_source(template,day,j)
                nxt,groups,scores,counts=h.transition(state,source,models,day,minimum=1)
                if j==0:self.assertEqual((nxt,groups,scores,counts),h.r.transition(state,source,models,minimum=1))
                self.assertEqual(sum(len(rows) for g in scores for rows in g["scores"].values()),48)
                dest=Path(t)/day;capture_pin=str(j)*64
                marker=h.publish(dest,secret,nxt,groups,scores,capture_pin,parent,synthetic=True)
                h.o.write(dest/"report.json",marker)
                self.assertEqual(h.verify(dest,secret,marker,parent,capture_pin,synthetic=True),(nxt,groups,scores))
                with self.assertRaisesRegex(ValueError,"CHAIN_SCOPE"):
                    h.verify(dest,secret,marker,parent,capture_pin)
                with self.assertRaisesRegex(ValueError,"CHAIN_SCOPE"):
                    h.verify(dest,secret,marker,"f"*64,capture_pin,synthetic=True)
                with self.assertRaisesRegex(ValueError,"CHAIN_SCOPE"):
                    h.verify(dest,secret,marker,parent,"f"*64,synthetic=True)
                parent=h.f.file_sha(dest/"report.json");state=nxt

    def test_transition_no_skip(self):
        cal,rec,chip,queue,source,_,_=fixture()
        with self.assertRaisesRegex(ValueError,"PARENT_DATE"):
            h.transition((cal,rec,chip,queue),source,models_fixture()[1],"2026-12-08",minimum=1)

    def test_workspace_prefix_and_missing_source(self):
        with TemporaryDirectory() as t:
            q=Path(t);(q/"2026-12-08").mkdir()
            with self.assertRaisesRegex(ValueError,"WORKSPACE_DATE_GAP"):h.workspace_days(q)
            (q/"2026-12-07").mkdir()
            self.assertEqual(h.workspace_days(q),h.c.schedule()[:2])
            (q/"2026-12-07"/"state").mkdir()
            with self.assertRaisesRegex(ValueError,"WORKSPACE_STAGE_GAP"):h.workspace_days(q)

if __name__=="__main__":unittest.main()
