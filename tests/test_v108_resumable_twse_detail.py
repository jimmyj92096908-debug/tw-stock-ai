import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from scripts import v108_resumable_twse_detail as v

A=("twse","1101","2024-07-01","CASH_DIVIDEND_CANDIDATE")
B=("twse","1101","2025-07-01","CASH_DIVIDEND_CANDIDATE")
C=("twse","1210","2024-08-01","RIGHTS_CANDIDATE")
SRC={"prior_close_candidate":"50","reference_price_candidate":"48"}

def raw(ident=A,heading=""):
    row=[ident[1]+"  ","測試","2 元／股",heading,"0 股","0 股","0 股",
         "0 元／股","0 股","0 股","0 股","0 股"]
    return json.dumps({"stat":"ok","fields":list(v.i.FIELDS),"data":[row]},ensure_ascii=False).encode()

def save(folder,ident=A,data=None):
    folder.mkdir()
    data=raw(ident) if data is None else data
    (folder/"source.raw").write_bytes(data)
    (folder/"receipt.json").write_text(json.dumps({"identity":list(ident),
        "source":v.g.URL,"params":v.g.params(ident),"captured_at_utc":"2026-12-04T00:00:00+00:00",
        "response_sha256":v.p.sha(data),"bytes":len(data)}),encoding="utf8")

class Batch(unittest.TestCase):
    def test_plan_stable_interleaving(self):
        ids=[A,B,C,("twse","1102","2024-07-02","CASH_DIVIDEND_CANDIDATE")]
        x=v.plan(ids)
        self.assertEqual(x[:3],[A,C,B])
        self.assertEqual(x,v.plan(reversed(ids)))
        self.assertEqual(set(x),set(ids))
        self.assertEqual(v.plan([]),[])
    def test_exact_schema(self):
        x=v.classify(raw(),A,SRC)
        self.assertTrue(x["simple_economics_candidate"])
        self.assertEqual(x["simple_reference_arithmetic"],"EXACT")
        self.assertFalse(x["model_admitted"])
        self.assertFalse(x["response_date_verified"])
    def test_nonblank_group_heading(self):
        x=v.classify(raw(heading="1 股"),A,SRC)
        self.assertEqual(x["status"],"GROUP_HEADING_REVIEW")
        self.assertFalse(x["simple_economics_candidate"])
        self.assertIsNone(x["simple_reference_residual"])
    def test_schema_quarantine(self):
        x=v.classify(b'{"stat":"no data"}',A,SRC)
        self.assertEqual(x["status"],"SCHEMA_REVIEW")
        self.assertFalse(x["model_admitted"])
    def test_job_replay_and_tamper(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder=Path(tmp)/v.stem(A)
            save(folder)
            x=v.read_job(folder,A,SRC)
            self.assertEqual(x["cash_per_share_candidate"],"2")
            self.assertEqual(x,v.read_job(folder,A,SRC))
            (folder/"source.raw").write_bytes(b"{}")
            with self.assertRaisesRegex(ValueError,"RAW_HASH"):
                v.read_job(folder,A,SRC)
    def test_receipt_date_scope(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder=Path(tmp)/v.stem(A)
            save(folder)
            with self.assertRaisesRegex(ValueError,"RECEIPT_SCOPE"):
                v.read_job(folder,B,SRC)
    def test_incomplete_reservation(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder=Path(tmp)/v.stem(A);folder.mkdir()
            with self.assertRaisesRegex(ValueError,"INCOMPLETE_JOB_REVIEW"):
                v.read_job(folder,A,SRC)
    def test_quarantine_replay(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder=Path(tmp)/v.stem(A);save(folder,data=b'{"stat":"no data"}')
            self.assertEqual(v.read_job(folder,A,SRC)["status"],"SCHEMA_REVIEW")
    def test_batch_resume_and_review(self):
        ids=list(v.g.PLAN)+[("twse",str(n),"2024-07-01","CASH_DIVIDEND_CANDIDATE") for n in range(3000,7581)]
        rows=[{"identity":x,"status":"DETAIL_POINTER_ONLY","variants":[{"candidate":{**SRC,"detail_query_date_candidate":x[2]}}]} for x in ids]
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);ledger=root/"ledger";ledger.mkdir()
            store=root/"v108j-twse-detail-store"
            calls=[]
            def fetch(ident):
                calls.append(ident)
                return raw(ident) if len(calls)<3 else b"{}"
            with patch.object(v,"gate",return_value={}),patch.object(v.e,"load",return_value=rows),patch.object(v.shutil,"disk_usage",return_value=type("Disk",(),{"free":2**40})()):
                a=v.run(root,root/"parent.json",ledger,store,limit=2,fetcher=fetch,pause=lambda _:None)
                self.assertEqual(a["new_saved_jobs"],2)
                b=v.run(root,root/"parent.json",ledger,store,limit=2,fetcher=fetch,pause=lambda _:None)
                self.assertEqual(b["status"],"V108J_BATCH_REVIEW")
                self.assertEqual(b["prior_saved_jobs"],2)
                self.assertEqual(b["new_saved_jobs"],1)
                c=v.run(root,root/"parent.json",ledger,store,limit=2,fetcher=fetch,pause=lambda _:None)
                self.assertEqual(c["http_request_attempts"],0)
                self.assertEqual(c["saved_jobs"],3)
                self.assertEqual(len(calls),3)
    def test_parent_pin(self):
        self.assertRegex(v.PARENT_SHA,r"^[a-f0-9]{64}$")
        with patch.object(v.p,"read_bounded",return_value=b"{}"),self.assertRaisesRegex(ValueError,"PARENT_SHA"):
            v.gate(Path("."))

if __name__=="__main__":unittest.main()
