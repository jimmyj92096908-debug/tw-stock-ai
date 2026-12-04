import io
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from datetime import datetime
from openpyxl import Workbook
from scripts import v110_tpex_xlsx_monthly_backfill as l
from scripts import v110_tpex_xlsx_reader as x
from tests.test_v110_tpex_month_context_parser import fixture

CAL=["2021-11-23","2021-12-01","2023-07-03","2026-10-01","2026-11-02"]

def csv_for(month):
    y,m=map(int,month.split("-"))
    return fixture(month=f"民國{y-1911}年{m}月",data=[
        [d[5:].replace("-","/"),"100","120"] for d in CAL if d.startswith(month+"-")])

RAW={m:csv_for(m) for m in l.PILOTS}
PILOTS={m:l.j.i.parse(raw,m,CAL) for m,raw in RAW.items()}

def workbook(month,*,split=False,price=100,base="87年(1998)/5/29",wrong_context=False,missing=False):
    wb=Workbook()
    y,m=map(int,month.split("-"))
    labels=["紡織纖維類\n指數","紡織纖維類\n報酬指數"]
    bs=[base,datetime(2015,12,31)]
    values=[price,120]
    groups=[([labels[0]],[bs[0]],[values[0]]),([labels[1]],[bs[1]],[values[1]])] if split else [(labels,bs,values)]
    for n,(ls,b,v) in enumerate(groups):
        ws=wb.active if n==0 else wb.create_sheet("Panel2")
        ws.append(["",f"民國{y-1911}年{1 if wrong_context else m}月"])
        ws.append(["指數種類",*ls])
        ws.append(["基期 Base",*b])
        ws.append(["日期 Day"])
        for d in CAL:
            if d.startswith(month+"-") and not missing:
                ws.append([datetime.fromisoformat(d),*v])
        ws.append(["平均",*v])
    out=io.BytesIO();wb.save(out);wb.close()
    return out.getvalue()

class XlsxBackfill(unittest.TestCase):
    def test_url(self):
        self.assertEqual(l.url("2021-11"),l.BASE+"/110/IDX3_11011.xlsx")
        self.assertEqual(l.url("2026-11"),l.USER_XLSX_EVIDENCE)
        with self.assertRaises(ValueError):l.url("2026-12")

    def test_single_and_multiple_panels(self):
        for split in (False,True):
            data=workbook("2021-11",split=split)
            z=x.workbook_table(data,"2021-11",CAL)
            self.assertEqual(len(z["panels"]),2 if split else 1)
            self.assertEqual(x.compare_pilot(z,RAW["2021-11"],"2021-11",CAL),2)
            self.assertEqual(l.review(data,"2021-11",CAL,PILOTS,RAW)["status"],"PILOT_SOURCE_MATCHED")

    def test_value_base_date_rejection(self):
        for kwargs,err in (({"price":101},"PILOT_VALUE_PARITY"),({"base":"87年(1998)/5/30"},"PILOT_BASE_OR_LABEL_PARITY"),
                           ({"wrong_context":True},"MONTH_CONTEXT"),({"missing":True},"DATE_ORDER")):
            z=l.review(workbook("2021-11",**kwargs),"2021-11",CAL,PILOTS,RAW)
            self.assertEqual(z["status"],"SOURCE_REVIEW")
            self.assertIn(err,z["reason"])

    def test_invalid_package(self):
        z=l.review(b"<html>error</html>","2021-11",CAL,PILOTS,RAW)
        self.assertEqual(z["status"],"SOURCE_REVIEW")
        self.assertEqual(z["reason"],"XLSX_SIGNATURE")

    def test_backfill_resume(self):
        with TemporaryDirectory() as tmp:
            root=Path(tmp);calls=[];pauses=[]
            def get(month):
                calls.append(month);return workbook(month)
            def go(limit):
                return l.batch(root,CAL,PILOTS,RAW,limit,fetcher=get,pause=pauses.append,
                    disk_usage=lambda _:SimpleNamespace(free=2*l.MIN_FREE))
            a=go(3)
            self.assertEqual(calls,list(l.PILOTS))
            self.assertEqual(a["pilot_source_matched_months"],3)
            self.assertEqual(a["candidate_complete_dates"],3)
            b=go(24)
            self.assertEqual(b["status"],"V110L_HISTORY_CANDIDATE_COMPLETE")
            self.assertEqual(b["candidate_complete_dates"],5)
            self.assertEqual(go(24)["http_request_attempts"],0)
            self.assertTrue((root/"2026-11"/"source.xlsx").is_file())
            self.assertEqual(b["approved_training_rows"],0)

    def test_failure_and_no_overwrite(self):
        with TemporaryDirectory() as tmp:
            root=Path(tmp)
            z=l.batch(root,CAL,PILOTS,RAW,3,fetcher=lambda _:b"<html>error</html>",
                pause=lambda _:None,disk_usage=lambda _:SimpleNamespace(free=2*l.MIN_FREE))
            self.assertEqual(z["status"],"V110L_SOURCE_REVIEW")
            self.assertEqual(z["http_request_attempts"],1)
            self.assertEqual(l.batch(root,CAL,PILOTS,RAW,3)["http_request_attempts"],0)
            (root/"2021-11"/"source.xlsx").write_bytes(b"changed")
            with self.assertRaisesRegex(ValueError,"RECEIPT_PARITY"):
                l.batch(root,CAL,PILOTS,RAW,0)


class NativeMonthHeader(unittest.TestCase):
    def make(self,mode="valid"):
        from openpyxl import load_workbook
        wb=load_workbook(io.BytesIO(workbook("2021-11")))
        ws=wb.active
        ws.title="Cells"
        ws.insert_rows(1,2)
        ws["B1"]="產業分類股價指數一覽表(1)"
        ws["B2"]="DAILY SECTOR INDEXES"
        ws["B3"]=datetime(2021,11,1)
        ws["B3"].number_format='"民""國"e"年"mm"月"'
        ws["L3"]=datetime(2021,11,1)
        ws["L3"].number_format=r"mmmm\ yyyy"
        if mode=="conflict":ws["L3"]=datetime(2021,10,1)
        if mode=="wrong_day":ws["B3"]=datetime(2021,11,2)
        if mode=="missing":
            ws["B3"]=None
            ws["L3"]=None
        if mode=="daily_format":
            ws["B3"].number_format="mm/dd"
            ws["L3"].number_format="mm/dd"
        out=io.BytesIO();wb.save(out);wb.close()
        return out.getvalue()

    def test_observed_native_formats(self):
        z=x.workbook_table(self.make(),"2021-11",CAL)
        self.assertEqual(x.compare_pilot(z,RAW["2021-11"],"2021-11",CAL),2)

    def test_conflicting_native_context(self):
        with self.assertRaisesRegex(ValueError,"MONTH_CONTEXT"):
            x.workbook_table(self.make("conflict"),"2021-11",CAL)

    def test_header_first_day_required(self):
        with self.assertRaisesRegex(ValueError,"MONTH_HEADER_DATE"):
            x.workbook_table(self.make("wrong_day"),"2021-11",CAL)

    def test_daily_dates_not_month_evidence(self):
        for mode in ("missing","daily_format"):
            with self.assertRaisesRegex(ValueError,"MONTH_CONTEXT"):
                x.workbook_table(self.make(mode),"2021-11",CAL)

if __name__=="__main__":unittest.main()
