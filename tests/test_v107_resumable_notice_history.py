import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from scripts import v107_resumable_notice_history as v

def tw(rows,fields=("證券代號","公告日期")):
    return json.dumps({"stat":"OK","fields":list(fields),"data":rows},ensure_ascii=False).encode()

class MonthlyHistory(unittest.TestCase):
    def test_month_count(self):
        self.assertEqual(len(v.months()),61)
        self.assertEqual(len(v.months())*len(v.p.URLS),244)
    def test_bounds(self):
        self.assertEqual(v.bounds("2021-11"),("2021-11-23","2021-11-30"))
        self.assertEqual(v.bounds("2026-11"),("2026-11-01","2026-11-27"))
        self.assertEqual(v.bounds("2024-02"),("2024-02-01","2024-02-29"))
    def test_outside(self):
        for x in ("2021-10","2026-12","2024-2"):
            with self.assertRaisesRegex(ValueError,"MONTH_SCOPE"):
                v.bounds(x)
    def test_jobs(self):
        self.assertEqual(v.job("twse","disposition","2023-03")[1]["startDate"],"20230301")
        self.assertEqual(v.job("tpex","attention","2023-03")[1]["endDate"],"112/03/31")
    def test_tw_attention(self):
        x=v.tw_attention(tw([["2330","112/03/06"],["2330","112/03/06"],["1589","112/03/07"]]),"2023-03-01","2023-03-31",("證券代號","公告日期"))
        self.assertEqual(x["source_rows"],3)
        self.assertEqual(x["duplicate_security_date_rows"],1)
        self.assertEqual(x["four_digit_candidates"],2)
        self.assertFalse(x["query_date_echo_independently_verified"])
    def test_official_attention_date_header(self):
        fields=("編號","證券代號","證券名稱","累計次數","注意交易資訊","日期","收盤價","本益比")
        raw=tw([[1,"2330","台積電",1,"測試","112/03/06","500","20"]],fields)
        x=v.tw_attention(raw,"2023-03-01","2023-03-31",fields)
        self.assertEqual(x["rows_by_announcement_date"],{"2023-03-06":1})
        self.assertEqual(x["four_digit_candidates"],1)
    def test_generic_date_requires_attention_anchors(self):
        with self.assertRaisesRegex(ValueError,"TW_ATTENTION_SCHEMA_REVIEW"):
            v.tw_table(tw([["2330","112/03/06"]],("證券代號","日期")))
    def test_ambiguous_date_alias_rejected(self):
        fields=("編號","證券代號","證券名稱","累計次數","注意交易資訊","日期","收盤價","本益比","公告日期")
        raw=tw([[1,"2330","台積電",1,"測試","112/03/06","500","20","112/03/06"]],fields)
        with self.assertRaisesRegex(ValueError,"TW_ATTENTION_SCHEMA_REVIEW"):
            v.tw_table(raw)
    def test_dotted_roc_attention_date(self):
        fields=("編號","證券代號","證券名稱","累計次數","注意交易資訊","日期","收盤價","本益比")
        raw=tw([[1,"2330","台積電",1,"測試","112.03.06","500","20"]],fields)
        x=v.tw_attention(raw,"2023-03-01","2023-03-31",fields)
        self.assertEqual(x["rows_by_announcement_date"],{"2023-03-06":1})
        self.assertEqual(v.tw_attention_date("115.11.27"),"2026-11-27")
    def test_attention_date_strict(self):
        for x in ("112.03/06","112.02.30","2023.03.06","112.3.06","112.03.06 ",1120306,None):
            with self.subTest(x=x),self.assertRaises(ValueError):
                v.tw_attention_date(x)
        self.assertEqual(v.tw_attention_date("113.02.29"),"2024-02-29")
    def test_dotted_date_out_of_window(self):
        with self.assertRaisesRegex(ValueError,"ATTENTION_DATE_OUTSIDE"):
            v.tw_attention(tw([["2330","112.02.28"]]),"2023-03-01","2023-03-31",("證券代號","公告日期"))
    def test_tw_schema_drift(self):
        with self.assertRaisesRegex(ValueError,"TW_ATTENTION_FIELD_DRIFT"):
            v.tw_attention(tw([["2330","112/03/06"]]),"2023-03-01","2023-03-31",("證券代號","公布日期"))
    def test_tw_outside(self):
        with self.assertRaisesRegex(ValueError,"ATTENTION_DATE_OUTSIDE"):
            v.tw_attention(tw([["2330","112/02/28"]]),"2023-03-01","2023-03-31",("證券代號","公告日期"))
    def test_disposition_month_scope(self):
        raw=json.dumps({"stat":"OK","title":"公布處置有價證券資訊 (112/03/01 至 112/03/31)","fields":list(v.semantic.TW),"data":[]},ensure_ascii=False).encode()
        self.assertEqual(v.parse("twse","disposition","2023-03",raw,())["source_rows"],0)
        with self.assertRaisesRegex(ValueError,"SCOPE"):
            v.semantic.parse("twse",raw,"2023-03-01","2023-03-31")
        with self.assertRaisesRegex(ValueError,"HISTORY_SCOPE"):
            v.semantic.parse("twse",raw,"2023-03-01","2023-04-01",history=True)
    def run_mock(self,root,fetch,months=("2023-03",),output="r.json"):
        folder=root/"pilot";folder.mkdir(exist_ok=True)
        recent=root/"recent";recent.mkdir(exist_ok=True)
        with patch.object(v,"baseline",return_value=()),patch.object(v,"parse",return_value={"source_rows":1}),patch.object(v,"fetch",side_effect=fetch) as f,patch.object(v.time,"sleep"):
            report=v.run(root,folder,recent,list(months),root/output)
            return report,f.call_count
    def test_resume_no_duplicate_http(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            a,n=self.run_mock(root,lambda *a:b"source")
            self.assertEqual(n,4)
            self.assertEqual(a["all_four_parsed_months"],1)
            b,n=self.run_mock(root,lambda *a:b"source",output="r2.json")
            self.assertEqual(n,0)
            self.assertEqual(b["parsed_source_month_jobs"],4)
    def test_block_and_no_retry(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            def bad(*a):raise ValueError("SOURCE_REVIEW")
            a,n=self.run_mock(root,bad)
            self.assertEqual(n,1)
            self.assertEqual(a["status"],"V107D_BATCH_BLOCKED")
            b,n=self.run_mock(root,lambda *a:b"source",output="r2.json")
            self.assertEqual(n,0)
            self.assertEqual(b["status"],"V107D_BATCH_BLOCKED")
    def test_tamper_stops_batch(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            self.run_mock(root,lambda *a:b"source")
            (root/v.STORE/"2023-03-twse-attention"/"source.raw").write_bytes(b"modified")
            a,n=self.run_mock(root,lambda *a:b"source",months=("2023-04",),output="r2.json")
            self.assertEqual(n,0)
            self.assertEqual(a["blocked"][0]["error_code"],"RAW_HASH")
    def test_batch_limit(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            a,n=self.run_mock(root,lambda *a:b"source",months=("2023-03","2024-06","2026-11"))
            self.assertEqual(n,12)
            self.assertEqual(a["parsed_source_month_jobs"],12)
            self.assertFalse(a["historical_coverage_verified"])
            self.assertFalse(a["trade_authorized"])
            self.assertEqual(a["model_release"],"BLOCKED")

class KnownQuarantine(unittest.TestCase):
    def fixture(self,root,extra=None):
        path=root/v.STORE/v.KNOWN_QUARANTINE_JOB
        path.mkdir(parents=True)
        rows=[
            [1,"113/06/03","3362","先進光",1,"113/06/04~113/06/17","連續三次","第一次處置","約每5分鐘撮合一次","100","20","link"],
            [2,"113/06/05","","","","","","","本日無處置資料","","",""],
            [3,"113/06/06","","","","","","","未辨識文字","","",""]]
        if extra is not None:rows.append(extra)
        raw=json.dumps({"stat":"ok","date":"20240601~20240630","tables":[{"title":"上櫃處置有價證券","fields":list(v.semantic.TP),"data":rows}]},ensure_ascii=False).encode()
        receipt=v.identity("tpex","disposition","2024-06") | {"status":"BLOCKED","error_type":"ValueError","error_code":"PLACEHOLDER_SCHEMA","bytes":len(raw),"sha256":v.p.sha(raw),"captured_at_utc":"2026-12-03T13:37:59+00:00"}
        (path/"source.raw").write_bytes(raw)
        v.p.write_json(path/"receipt.json",receipt)
        return path,receipt
    def test_preserves_original_and_unknown_row(self):
        with tempfile.TemporaryDirectory() as tmp:
            path,r=self.fixture(Path(tmp))
            before=(path/"receipt.json").read_bytes()
            with patch.object(v,"KNOWN_QUARANTINE_SHA",r["sha256"]):
                x=v.review_known_quarantine(path)
            self.assertEqual(x["original_source_rows"],3)
            self.assertEqual(x["quarantined_row_count"],1)
            self.assertEqual(x["quarantined_rows"][0]["original_row_index"],2)
            self.assertEqual(x["derived_subset_summary"]["candidate_rows"],1)
            self.assertFalse(x["counts_as_parsed_job"])
            self.assertEqual((path/"receipt.json").read_bytes(),before)
    def test_hash_mismatch(self):
        with tempfile.TemporaryDirectory() as tmp:
            path,r=self.fixture(Path(tmp))
            with self.assertRaisesRegex(ValueError,"QUARANTINE_HASH"):
                v.review_known_quarantine(path)
    def test_other_malformed_security_row_blocks(self):
        with tempfile.TemporaryDirectory() as tmp:
            path,r=self.fixture(Path(tmp),[4,"113/06/07","2330","台積電",1,"invalid","reason","measure","content","","",""])
            with patch.object(v,"KNOWN_QUARANTINE_SHA",r["sha256"]),self.assertRaisesRegex(ValueError,"INTERVAL"):
                v.review_known_quarantine(path)
    def test_explicit_continue_does_not_count_quarantine(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            path,r=self.fixture(root)
            folder=root/"pilot";folder.mkdir()
            recent=root/"recent";recent.mkdir()
            # No new source interpretation is mocked for the quarantined raw.
            review=v.review_known_quarantine
            with patch.object(v,"KNOWN_QUARANTINE_SHA",r["sha256"]),patch.object(v,"baseline",return_value=()),patch.object(v,"fetch",return_value=b"source") as f,patch.object(v.time,"sleep"):
                observed=review(path)
                with patch.object(v,"review_known_quarantine",return_value=observed),patch.object(v,"parse",return_value={"source_rows":1}):
                    a=v.run(root,folder,recent,["2024-06"],root/"r.json")
                    self.assertEqual(f.call_count,0)
                    self.assertEqual(a["status"],"V107D_BATCH_BLOCKED")
                    b=v.run(root,folder,recent,["2024-06"],root/"r2.json",allow_known_quarantine=True)
                    self.assertEqual(f.call_count,3)
                    self.assertEqual(b["status"],"V107D_BATCH_PARTIAL_QUARANTINE")
                    self.assertEqual(b["parsed_source_month_jobs"],3)
                    self.assertEqual(b["quarantined_source_month_jobs"],1)
                    self.assertEqual(b["all_four_parsed_months"],0)
                    self.assertEqual(b["approved_training_rows"],0)
                    self.assertFalse(b["historical_coverage_verified"])

class ReviewedPlaceholder(unittest.TestCase):
    def body(self,rows,month="2026-11"):
        a,b=v.bounds(month)
        return json.dumps({"stat":"ok","date":a.replace("-","")+"~"+b.replace("-",""),
            "tables":[{"title":"上櫃處置有價證券","fields":list(v.semantic.TP),"data":rows}]},ensure_ascii=False).encode()
    def placeholder(self,name=" "*16,day="115/11/25"):
        return [1,day,"",name,"","","","","本日無處置資料","","",""]
    def notice(self,sid="3362"):
        return [2,"115/11/23",sid,"股票",1,"115/11/24~115/11/30","連續三次","第一次處置","約每2分鐘撮合一次","100","20","link"]
    def fixture(self,root,rows=None):
        month="2026-11";path=root/v.STORE/(month+"-tpex-disposition")
        path.mkdir(parents=True)
        raw=self.body([self.placeholder(),self.notice()] if rows is None else rows)
        receipt=v.identity("tpex","disposition",month)|{"status":"BLOCKED","error_type":"ValueError","error_code":"PLACEHOLDER_SCHEMA","bytes":len(raw),"sha256":v.p.sha(raw),"captured_at_utc":"2026-12-04T04:52:20+00:00"}
        (path/"source.raw").write_bytes(raw);v.p.write_json(path/"receipt.json",receipt)
        return path,receipt
    def test_padded_and_empty_name(self):
        x=v.parse("tpex","disposition","2026-11",self.body([self.placeholder(),self.placeholder("",day="115/11/26"),self.notice()]),())
        self.assertEqual(x["source_rows"],3)
        self.assertEqual(x["candidate_rows"],1)
        self.assertEqual(x["no_new_notice_placeholder_dates"],["2026-11-25","2026-11-26"])
        self.assertTrue(x["empty_announcement_not_normal_trading"])
    def test_not_general_whitespace_or_unknown_text(self):
        for bad in (self.placeholder("股票"),self.placeholder("\t"),self.placeholder(None)):
            with self.subTest(row=bad),self.assertRaisesRegex(ValueError,"PLACEHOLDER_SCHEMA"):
                v.parse("tpex","disposition","2026-11",self.body([bad]),())
        bad=self.placeholder();bad[8]="未知"
        with self.assertRaisesRegex(ValueError,"PLACEHOLDER_SCHEMA"):
            v.parse("tpex","disposition","2026-11",self.body([bad]),())
        bad=self.placeholder();bad[5]=" "
        with self.assertRaisesRegex(ValueError,"PLACEHOLDER_SCHEMA"):
            v.parse("tpex","disposition","2026-11",self.body([bad]),())
    def test_replay_full_body_immutable(self):
        with tempfile.TemporaryDirectory() as tmp:
            path,r=self.fixture(Path(tmp));before=(path/"receipt.json").read_bytes();raw=(path/"source.raw").read_bytes()
            with patch.dict(v.REVIEWED_PLACEHOLDER_PINS,{path.name:r["sha256"]}):
                x=v.replay_reviewed_placeholder(path)
            self.assertEqual(x["status"],"PARSED")
            self.assertEqual(x["summary"]["source_rows"],2)
            self.assertEqual(x["reviewed_padding_rows"],[{"row_index":0,"date":"2026-11-25","name_padding_length":16}])
            self.assertEqual((path/"receipt.json").read_bytes(),before)
            self.assertEqual((path/"source.raw").read_bytes(),raw)
    def test_pin_and_receipt_required(self):
        with tempfile.TemporaryDirectory() as tmp:
            path,r=self.fixture(Path(tmp))
            with self.assertRaisesRegex(ValueError,"REVIEWED_HASH"):
                v.replay_reviewed_placeholder(path)
            with patch.dict(v.REVIEWED_PLACEHOLDER_PINS,{path.name:r["sha256"]}):
                r["error_code"]="OTHER"
                (path/"receipt.json").write_text(json.dumps(r),encoding="utf-8")
                with self.assertRaisesRegex(ValueError,"REVIEWED_RECEIPT"):
                    v.replay_reviewed_placeholder(path)
    def test_unrelated_bad_row_blocks_recovery(self):
        with tempfile.TemporaryDirectory() as tmp:
            bad=self.placeholder("股票")
            path,r=self.fixture(Path(tmp),[self.placeholder(),bad])
            with patch.dict(v.REVIEWED_PLACEHOLDER_PINS,{path.name:r["sha256"]}),self.assertRaisesRegex(ValueError,"PLACEHOLDER_SCHEMA"):
                v.replay_reviewed_placeholder(path)
    def test_june_exact_owner_parity(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);month="2024-06";path=root/v.STORE/v.KNOWN_QUARANTINE_JOB;path.mkdir(parents=True)
            rows=[self.placeholder(day="113/06/"+d) for d in ("25","24","19","14","13","07")]
            for i in range(43):
                n=self.notice(str(3000+i));n[1]="113/06/03";n[5]="113/06/04~113/06/17";rows.append(n)
            raw=self.body(rows,month);r=v.identity("tpex","disposition",month)|{"status":"BLOCKED","error_type":"ValueError","error_code":"PLACEHOLDER_SCHEMA","bytes":len(raw),"sha256":v.p.sha(raw),"captured_at_utc":"2026-12-03T13:37:59+00:00"}
            (path/"source.raw").write_bytes(raw);v.p.write_json(path/"receipt.json",r)
            with patch.dict(v.REVIEWED_PLACEHOLDER_PINS,{path.name:r["sha256"]}):
                x=v.replay_reviewed_placeholder(path)
            self.assertEqual(x["summary"]["candidate_rows"],43)
            self.assertEqual(len(x["reviewed_padding_rows"]),6)
    def test_batch_recovered_counts_and_no_refetch(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);path,r=self.fixture(root)
            folder=root/"pilot";folder.mkdir();recent=root/"recent";recent.mkdir()
            # Populate the other three source jobs with controlled fixtures.
            with patch.dict(v.REVIEWED_PLACEHOLDER_PINS,{path.name:r["sha256"]}),patch.object(v,"baseline",return_value=()),patch.object(v,"fetch",return_value=b"source") as f,patch.object(v.time,"sleep"):
                real=v.parse
                def parse(m,k,month,raw,fields):
                    return real(m,k,month,raw,fields) if (m,k)==("tpex","disposition") else {"source_rows":1}
                with patch.object(v,"parse",side_effect=parse):
                    x=v.run(root,folder,recent,["2026-11"],root/"r.json",replay_reviewed=True)
                    self.assertEqual(x["status"],"V107D_BATCH_COMPLETE")
                    self.assertEqual(x["recovered_source_month_jobs"],1)
                    self.assertEqual(x["parsed_source_month_jobs"],4)
                    self.assertEqual(f.call_count,3)
                    self.assertEqual(x["approved_training_rows"],0)
                    y=v.run(root,folder,recent,["2026-11"],root/"r2.json",replay_reviewed=True)
                    self.assertEqual(y["http_request_attempts"],0)
                    self.assertEqual(f.call_count,3)

if __name__=="__main__":unittest.main()
