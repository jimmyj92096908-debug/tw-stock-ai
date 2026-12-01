"""Synthetic two-session end-to-end integration; no owner key or network."""
import contextlib
import hashlib
import io
import json
import tempfile
import unittest
from datetime import date,timedelta
from fractions import Fraction
from pathlib import Path
from unittest.mock import patch
import numpy as np
from scripts import v51_daily_increment_research as runner
from scripts.v51_continuation_seed import compact
from scripts.v51_raw_factor_snapshot import vectors
from scripts.v51_mops_candidate_freeze import NAMES,COLS,HORIZON
from scripts.v51_mops_daily_score import digest
from scripts.v51_daily_bundle import read_marker
from scripts.v51_session_resume import load_prior
from scripts.v51_daily_chip_research import normalize
from scripts.v51_institutional_daily_windows import TWSE_FIELDS,TPEX_FIELDS

KEY=b"x"*32
LAG="2026-11-30"
SIGNAL="2026-12-01"

def fixture():
    days=[]
    d=date.fromisoformat(LAG)
    while len(days)<240:
        if d.weekday()<5:
            days.append(d.isoformat())
        d-=timedelta(days=1)
    days.reverse()
    records=[]
    queue=[]
    chip=[]
    prices={}
    for m,base in (("tpex",6000),("twse",2000)):
        for i in range(10):
            s=str(base+i)
            bars=[{"market":m,"stock_id":s,"trade_date":d,"open":10.,"high":12.,
                   "low":9.,"close":11.,"volume":100+i} for d in days]
            raw20=[[d,100000,110000,100+i] for d in days[-20:]]
            r=compact(m,s,Fraction(1),bars,raw20,list(vectors(bars))[-1])
            records.append(r)
            q=[[1+i,2,-3]]*20
            queue.append([m,s,q])
            z=normalize(np.asarray([v[1:] for v in raw20],dtype=np.int64),19,
                        tuple(sum(v[j] for v in q) for j in range(3)))
            chip.append([m,s,list(z)])
            bar={"market":m,"stock_id":s,"open":11.,"high":13.,"low":10.,"close":12.,"volume":200+i}
            for k in (("quote",) if m=="twse" else ("regular","full")):
                prices.setdefault((m,k),{})[m,s]=bar
    models={}
    for j,name in enumerate(NAMES):
        p={"horizon_sessions":HORIZON,"feature_columns":list(COLS),
           "mean":[0.]*15,"std":[1.]*15,"weights":[float(j+1)]*15,"intercept":0.}
        models[name]={**p,"coefficient_payload_sha256":digest(p)}
    return days,records,chip,queue,prices,{"models":models}

def bodies(signal):
    day=date.fromisoformat(signal)
    return {"twse":{"date":day.strftime("%Y%m%d"),"stat":"OK","fields":list(TWSE_FIELDS),
                    "data":[[str(i),"fixture"]+[0]*17 for i in range(2000,2500)]},
            "tpex":{"date":day.strftime("%Y%m%d"),"stat":"ok","tables":[
                {"date":f"{day.year-1911}/{day.month:02d}/{day.day:02d}","fields":list(TPEX_FIELDS),
                 "columnNum":25,"data":[[str(i),"fixture"]+[0]*22 for i in range(6000,6500)]},{}]}}

class DailyEndToEnd(unittest.TestCase):
    def run_fixture(self,root,data,signal,*,prior=None,missing_chip=False,blocked_quote=False):
        days,records,chip,queue,prices,manifest=data
        report=root/("report-"+signal+".json")
        archive=root/("archive-"+signal+".v51seed")
        tech=root/("tech-"+signal+".v51seed")
        next_chip=root/("chip-"+signal+".v51seed")
        marker=root/("marker-"+signal+".v51seed")
        dummy=root/"fixture.json"
        if not dummy.exists():
            dummy.write_text("{}",encoding="utf-8")
        args=["runner","--root",str(root),"--calendar-supplement",str(dummy),
              "--vault",str(dummy),"--manifest",str(dummy),"--signal-date",signal,
              "--retrieve-after-close","--research-archive",str(archive),
              "--next-technical-seed",str(tech),"--next-chip-state",str(next_chip),
              "--completion-marker",str(marker),"--output",str(report)]
        if prior is None:
            args+=["--seed-report",str(dummy),"--chip-report",str(dummy)]
        else:
            raw=json.dumps([SIGNAL,signal]).encode()
            tail=root/"tail.json"
            tail.write_bytes(raw)
            args+=["--prior-marker",str(prior),"--session-tail",str(tail),
                   "--session-tail-sha256",hashlib.sha256(raw).hexdigest()]
        def sources(dest,result,*,signal):
            for m,k,url,params in runner.quote_jobs(signal=signal):
                status="PARSED_DATED_QUOTE" if k in ("quote","regular","full") else "EXACT_NO_MATCH_NOT_COVERAGE"
                if blocked_quote and k=="quote":
                    status="BLOCKED"
                result["source_receipts"].append({"market":m,"kind":k,"date":signal,"status":status})
            result["http_request_attempts"]=7
            return prices,set()
        def retrieve(dest,d,gate):
            data=bodies(d)
            rec=[{"market":m,"date":d,"status":"ARITHMETIC_CANDIDATE"} for m in ("twse","tpex")]
            if missing_chip:
                return {"twse":data["twse"]},rec[:1]+[{"market":"tpex","date":d,"status":"BLOCKED"}],2
            return data,rec,2
        with contextlib.ExitStack() as stack:
            stack.enter_context(patch("sys.argv",args))
            stack.enter_context(patch.object(runner,"load_frozen_calendar",return_value=days[:-1]))
            stack.enter_context(patch.object(runner,"validate_manifest",return_value=manifest))
            stack.enter_context(patch.object(runner,"seed_report",return_value={}))
            stack.enter_context(patch.object(runner,"verify_states",return_value=(records,chip,queue)))
            stack.enter_context(patch("scripts.twse_archive_key_vault.load_archive_key_hex",return_value="fixture"))
            stack.enter_context(patch.object(runner,"secret_from_key",return_value=KEY))
            stack.enter_context(patch.object(runner,"time_gate",return_value=True))
            stack.enter_context(patch.object(runner,"run_sources",side_effect=sources))
            stack.enter_context(patch("scripts.v51_daily_queue_advance.retrieve",side_effect=retrieve))
            stack.enter_context(patch("requests.sessions.Session.request",side_effect=AssertionError("Network forbidden")))
            stack.enter_context(contextlib.redirect_stdout(io.StringIO()))
            runner.main()
        return json.loads(report.read_text(encoding="utf-8")),marker,archive,tech,next_chip

    def test_two_full_sessions_and_authenticated_parent(self):
        data=fixture()
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)
            r,marker,_,_,_=self.run_fixture(root,data,SIGNAL)
            self.assertEqual(r["status"],"DAILY_RESEARCH_BUNDLE_COMMITTED")
            self.assertEqual(r["research_score_rows"],40)
            self.assertEqual(r["next_chip_normalized_rows"],20)
            self.assertEqual(r["next_chip_queue_rows"],1000)
            first=read_marker(root,marker,KEY)
            self.assertEqual(first["counts"]["technical_rows"],20)
            loaded=load_prior(root,marker,KEY,data[0]+[SIGNAL])
            self.assertEqual(len(loaded[0]),20)
            self.assertEqual(len(loaded[1]),20)
            r2,marker2,_,_,_=self.run_fixture(root,data,"2026-12-02",prior=marker)
            self.assertEqual(r2["status"],"DAILY_RESEARCH_BUNDLE_COMMITTED")
            self.assertEqual(r2["research_score_rows"],40)
            self.assertEqual(r2["chip_reference_date"],SIGNAL)
            self.assertEqual(read_marker(root,marker2,KEY)["technical_proof"]["parent_completion_marker_sha256"],
                             hashlib.sha256(marker.read_bytes()).hexdigest())
            self.assertFalse(r2["trade_authorized"])
            self.assertEqual(r2["new_predictions_issued"],0)

    def test_missing_chip_preserves_partial_without_marker(self):
        with tempfile.TemporaryDirectory() as d:
            r,marker,archive,tech,chip=self.run_fixture(Path(d),fixture(),SIGNAL,missing_chip=True)
            self.assertEqual(r["status"],"DAILY_RESEARCH_SCORES_ENCRYPTED_NEXT_CHIP_PARTIAL")
            self.assertTrue(archive.is_file() and tech.is_file())
            self.assertFalse(chip.exists() or marker.exists())

    def test_blocked_quote_prevents_all_outputs(self):
        with tempfile.TemporaryDirectory() as d:
            r,*paths=self.run_fixture(Path(d),fixture(),SIGNAL,blocked_quote=True)
            self.assertEqual(r["status"],"DAILY_RESEARCH_SOURCE_PARTIAL")
            self.assertFalse(any(p.exists() for p in paths))
