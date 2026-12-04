import copy
import io
import unittest
from datetime import datetime
from pathlib import Path
from tempfile import TemporaryDirectory
from openpyxl import load_workbook
from scripts import v110_tpex_sector_value_archive as m
from tests.test_v110_tpex_xlsx_monthly_backfill import CAL,PILOTS,RAW,workbook

def fixture_store(root):
    jobs=[]
    for month in m.l.j.plan(CAL):
        data=workbook(month)
        if month=="2021-11":
            wb=load_workbook(io.BytesIO(data))
            ws=wb.active
            ws.insert_rows(5)
            ws.cell(5,1,datetime(2021,11,1))
            ws.cell(5,2,99)
            ws.cell(5,3,119)
            buf=io.BytesIO();wb.save(buf);wb.close()
            data=buf.getvalue()
        folder=root/month;folder.mkdir()
        (folder/"source.xlsx").write_bytes(data)
        x=m.l.x.workbook_table(data,month,CAL)
        jobs.append({"month":month,"sha256":m.p.sha(data),"source_sha256":m.p.sha(data),
            "bytes":len(data),"url":m.l.url(month),"captured_at_utc":"2026-12-04T18:00:00+00:00",
            "schema_labels":sorted(x["bases"]),"index_bases":x["bases"],"panels":x["panels"],
            **{k:x[k] for k in ("matched_dates","monthly_date_rows","price_columns","total_return_columns")}})
    return jobs

def parent_report():
    r={"status":"V110L_HISTORY_CANDIDATE_COMPLETE","reference_months":61,"saved_source_jobs":61,
       "candidate_complete_months":61,"reference_sessions":1216,"candidate_complete_dates":1216,
       "endpoint_pilot_verified":True,"pilot_source_matched_months":3,"missing_months":[],
       "stop_reason":None,"http_request_attempts":10,"cache_bytes":1298014,"model_release":"BLOCKED",
       "jobs":[{"compared_pilot_cells":2640}]+[{"compared_pilot_cells":0} for _ in range(60)]}
    for key in ("sector_price_rows_admitted","sector_total_return_rows_admitted","approved_training_rows",
                "approved_total_return_rows","model_fit_runs","production_neon_writes","line_messages_sent"):
        r[key]=0
    for key in ("historical_availability_verified","historical_sector_membership_verified",
                "tpex_sector_history_verified","source_origin_authenticated","trade_authorized"):
        r[key]=False
    return r

class ValueArchive(unittest.TestCase):
    def test_archive_and_boundary(self):
        with TemporaryDirectory() as tmp:
            root=Path(tmp)
            jobs=fixture_store(root)
            r=m.collect(root,CAL,jobs,PILOTS)
            self.assertEqual(r["kind_counts"],{"price":5,"total_return":5})
            self.assertEqual(r["outside_window_dates"],["2021-11-01"])
            self.assertEqual(len(r["outside_window_rows"]),2)
            self.assertTrue(all(z["historical_available_at"] is None and z["model_admitted"] is False
                for z in r["rows"]+r["outside_window_rows"]))
            self.assertEqual(r,m.collect(root,CAL,jobs,PILOTS))

    def test_source_pin(self):
        with TemporaryDirectory() as tmp:
            root=Path(tmp);jobs=fixture_store(root)
            (root/"2021-11"/"source.xlsx").write_bytes(b"changed")
            with self.assertRaisesRegex(ValueError,"SOURCE_PIN"):
                m.collect(root,CAL,jobs,PILOTS)

    def test_roster_schema_and_base(self):
        with TemporaryDirectory() as tmp:
            root=Path(tmp);jobs=fixture_store(root)
            with self.assertRaisesRegex(ValueError,"MONTH_ROSTER"):
                m.collect(root,CAL,jobs[:-1],PILOTS)
            bad=copy.deepcopy(jobs);bad[0]["schema_labels"]=[]
            with self.assertRaisesRegex(ValueError,"HISTORICAL_SCHEMA"):
                m.collect(root,CAL,bad,PILOTS)
            bad=copy.deepcopy(jobs);bad[0]["index_bases"]={}
            with self.assertRaisesRegex(ValueError,"SOURCE_METADATA_PARITY"):
                m.collect(root,CAL,bad,PILOTS)

    def test_exact_offline_replay(self):
        r=parent_report()
        replay={**r,"http_request_attempts":0}
        m.replay_gate(r,replay)
        with self.assertRaisesRegex(ValueError,"OFFLINE_REQUIRED"):
            m.replay_gate(r,r)
        with self.assertRaisesRegex(ValueError,"PARENT_REPLAY_PARITY"):
            m.replay_gate(r,{**replay,"cache_bytes":1})
        with self.assertRaisesRegex(ValueError,"SAFETY_approved_training_rows"):
            m.replay_gate({**r,"approved_training_rows":1},{**replay,"approved_training_rows":1})

if __name__=="__main__":unittest.main()
