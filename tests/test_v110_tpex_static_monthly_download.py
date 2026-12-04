import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch
from scripts import v110_tpex_static_monthly_download as k
from tests.test_v110_tpex_month_context_parser import fixture

CAL=["2021-11-23","2021-12-01","2023-07-03","2026-10-01","2026-11-02"]

def raw_for(month):
    y,m=map(int,month.split("-"))
    dates=[d for d in CAL if d.startswith(month+"-")]
    return fixture(month=f"民國{y-1911}年{m}月",
        data=[[d[5:].replace("-","/"),"100","120"] for d in dates])

RAW={m:raw_for(m) for m in k.PILOTS}
PILOTS={m:k.j.i.parse(raw,m,CAL) for m,raw in RAW.items()}

class StaticSource(unittest.TestCase):
    def test_url(self):
        self.assertEqual(k.url("2021-11"),k.BASE+"/110/IDX3_11011.csv")
        self.assertEqual(k.url("2026-11"),k.USER_XLSX_EVIDENCE.replace(".xlsx",".csv"))
        for m in ("2021-10","2026-12","2023-7","../2023-07","2023-13"):
            with self.assertRaises(ValueError):k.url(m)

    def test_full_cell_parity(self):
        self.assertEqual(k.csv_cells(RAW["2021-11"]),
            k.csv_cells(RAW["2021-11"].decode("utf-8-sig").encode("utf-8")))
        self.assertEqual(k.review(RAW["2021-11"],"2021-11",CAL,PILOTS,RAW)["status"],"PILOT_SOURCE_MATCHED")
        bad=RAW["2021-11"].replace(b"100,120",b"101,120")
        self.assertNotEqual(bad,RAW["2021-11"])
        self.assertEqual(k.review(bad,"2021-11",CAL,PILOTS,RAW)["reason"],"PILOT_CSV_CELL_PARITY")

    def test_resume_and_finish(self):
        with TemporaryDirectory() as tmp:
            root=Path(tmp);calls=[];pauses=[]
            def get(month):
                calls.append(month);return raw_for(month)
            def go(limit):
                return k.batch(root,CAL,PILOTS,RAW,limit,fetcher=get,pause=pauses.append,
                    disk_usage=lambda _:SimpleNamespace(free=2*k.MIN_FREE))
            a=go(3)
            self.assertEqual(calls,list(k.PILOTS))
            self.assertEqual(a["pilot_source_matched_months"],3)
            self.assertEqual(a["candidate_complete_dates"],3)
            self.assertEqual(a["http_request_attempts"],3)
            self.assertEqual(pauses,[5,5])
            b=go(24)
            self.assertEqual(calls,list(k.PILOTS)+["2021-12","2026-11"])
            self.assertEqual(b["status"],"V110K_HISTORY_CANDIDATE_COMPLETE")
            self.assertEqual(b["candidate_complete_dates"],5)
            self.assertEqual(b["http_request_attempts"],2)
            self.assertEqual(go(24)["http_request_attempts"],0)

    def test_invalid_source_stops_and_is_preserved(self):
        with TemporaryDirectory() as tmp:
            root=Path(tmp);calls=[]
            def get(month):
                calls.append(month);return b"<html>error</html>"
            args=dict(fetcher=get,pause=lambda _:None,disk_usage=lambda _:SimpleNamespace(free=2*k.MIN_FREE))
            a=k.batch(root,CAL,PILOTS,RAW,24,**args)
            self.assertEqual(a["status"],"V110K_SOURCE_REVIEW")
            self.assertEqual(calls,[k.PILOTS[0]])
            self.assertFalse(a["endpoint_pilot_verified"])
            self.assertEqual(k.batch(root,CAL,PILOTS,RAW,24,**args)["http_request_attempts"],0)
            self.assertEqual((root/k.PILOTS[0]/"source.csv").read_bytes(),b"<html>error</html>")

    def test_transport_failure_no_new_job(self):
        with TemporaryDirectory() as tmp:
            root=Path(tmp)
            def get(_):raise ValueError("HTTP_404")
            a=k.batch(root,CAL,PILOTS,RAW,3,fetcher=get,pause=lambda _:None,
                disk_usage=lambda _:SimpleNamespace(free=2*k.MIN_FREE))
            self.assertEqual(a["http_request_attempts"],1)
            self.assertTrue(a["stop_reason"].endswith("HTTP_404"))
            self.assertEqual(list(root.iterdir()),[])

    def test_tamper_and_capacity(self):
        with TemporaryDirectory() as tmp:
            root=Path(tmp)
            a=k.batch(root,CAL,PILOTS,RAW,3,fetcher=lambda _:self.fail("network"),
                disk_usage=lambda _:SimpleNamespace(free=0))
            self.assertEqual(a["stop_reason"],"CAPACITY_LIMIT")
            month=k.PILOTS[0]
            k.save_job(root/month,month,RAW[month],CAL,PILOTS,RAW)
            (root/month/"source.csv").write_bytes(b"tampered")
            with self.assertRaisesRegex(ValueError,"RECEIPT_PARITY"):
                k.batch(root,CAL,PILOTS,RAW,0)

    def test_full_run_parent_and_scope(self):
        with TemporaryDirectory() as tmp:
            root=Path(tmp).absolute()
            inputs=root/"inputs";inputs.mkdir()
            for m,raw in RAW.items():(inputs/(m+".csv")).write_bytes(raw)
            pilot=root/"pilot.json";pilot.write_text(json.dumps({"reports":list(PILOTS.values())},ensure_ascii=False),encoding="utf-8")
            inv=root/"inventory.json"
            prior={"status":"V110J_MONTH_INVENTORY_COMPLETE","candidate_complete_months":3,
                "candidate_complete_dates":46,"missing_months":["fixture"]*58,"model_release":"BLOCKED"}
            raw=json.dumps(prior).encode();inv.write_bytes(raw)
            with patch.object(k,"PARENT_SHA",k.p.sha(raw)),patch.object(k.j,"run",return_value=prior),patch.object(k.j.i.h.g,"gate",return_value={"rows":[{"date":d} for d in CAL]}):
                r=k.run(root,root/"archive.json",inputs,root/"parent.json",pilot,inv,root/"v110k-tpex-static-cache",0)
                self.assertEqual(r["http_request_attempts"],0)
                self.assertEqual(r["approved_training_rows"],0)
                self.assertEqual(r["model_release"],"BLOCKED")

if __name__=="__main__":unittest.main()
