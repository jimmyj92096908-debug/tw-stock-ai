import csv
import io
import unittest
from scripts import v110_tpex_month_context_parser as v

def fixture(month="民國110年11月",data=None,headers=None):
    rows=[["","產業分類股價指數一覽表(1)",""],
        ["","DAILY SECTOR INDEXES",""],
        ["",month,"November 2021"],
        headers or ["指數種類","紡織纖維類\n指數","紡織纖維類\n報酬指數"],
        ["Classification","Textile","Textile - Total Return Index"],
        ["基期 Base","87年(1998)/5/29","104年(2015)12/31"],
        ["日期 Day","",""]]
    rows+=data if data is not None else [["11/22","100","120"],["11/23","101.25","121.55"],["11/24","102","--"],["平均","101","120"]]
    s=io.StringIO(newline="")
    csv.writer(s).writerows(rows)
    return s.getvalue().encode("utf-8-sig")

CAL=["2021-11-23","2021-11-24","2021-12-01"]

class MonthContext(unittest.TestCase):
    def test_observed_schema(self):
        r=v.parse(fixture(),"2021-11",CAL)
        self.assertEqual(r["status"],"DATE_MATCHED_VALUE_REVIEW")
        self.assertEqual(r["matched_dates"],2)
        self.assertEqual(r["outside_reference_dates"],["2021-11-22"])
        self.assertEqual(r["price_columns"],1)
        self.assertEqual(r["total_return_columns"],1)
        self.assertEqual(r["columns"][0]["label"],"紡織纖維類指數")
        self.assertEqual(r["columns"][1]["kind"],"total_return")
        self.assertEqual(r["unreviewed_token_count"],1)
        self.assertEqual(r["sector_total_return_rows_admitted"],0)
        self.assertEqual(r["sector_price_rows_admitted"],0)
        self.assertEqual(len(r["footer_rows"]),1)

    def test_wrong_header_month(self):
        with self.assertRaisesRegex(ValueError,"MONTH_CONTEXT"):
            v.parse(fixture(month="民國110年10月"),"2021-11",CAL)

    def test_invalid_dates(self):
        for token,err in (("11/31","INVALID_DAY"),("12/01","WRONG_MONTH"),("23","UNRECOGNIZED_DATE")):
            with self.assertRaisesRegex(ValueError,err):
                v.parse(fixture(data=[[token,"100","120"]]),"2021-11",CAL)

    def test_duplicate_and_order(self):
        for ds in (["11/23","11/23"],["11/24","11/23"]):
            with self.assertRaisesRegex(ValueError,"DATE_ORDER_OR_DUPLICATE"):
                v.parse(fixture(data=[[d,"100","120"] for d in ds]),"2021-11",CAL)

    def test_inside_window_extra(self):
        r=v.parse(fixture(data=[[d,"100","120"] for d in ("11/23","11/24","11/25")]),"2021-11",CAL)
        self.assertEqual(r["status"],"SOURCE_REVIEW")
        self.assertEqual(r["unexpected_in_window_dates"],["2021-11-25"])

    def test_missing_date(self):
        r=v.parse(fixture(data=[["11/23","100","120"]]),"2021-11",CAL)
        self.assertEqual(r["missing_dates"],["2021-11-24"])
        self.assertEqual(r["status"],"SOURCE_REVIEW")

    def test_unpaired_headers(self):
        with self.assertRaisesRegex(ValueError,"INDEX_PAIR"):
            v.parse(fixture(headers=["指數種類","紡織纖維類指數","鋼鐵類報酬指數"]),"2021-11",CAL)

    def test_data_width(self):
        with self.assertRaisesRegex(ValueError,"DATA_WIDTH"):
            v.parse(fixture(data=[["11/23","100"]]),"2021-11",CAL)


class RunIntegration(unittest.TestCase):
    def test_run_persisted_parent_and_csv_replay(self):
        from datetime import date, timedelta
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from unittest.mock import patch
        import json
        groups={
            "2021-11":[f"2021-11-{d:02d}" for d in (23,24,25,26,29,30)],
            "2023-07":[f"2023-07-{d:02d}" for d in range(1,21)],
            "2026-10":[f"2026-10-{d:02d}" for d in range(1,21)],
        }
        filler=[]
        day=date(2022,1,1)
        while len(filler)<1170:
            if day.isoformat()[:7] not in groups:
                filler.append(day.isoformat())
            day+=timedelta(days=1)
        cal=sorted(filler+[d for dates in groups.values() for d in dates])
        self.assertEqual(len(cal),1216)
        ref={"rows":[{"date":d} for d in cal]}
        with TemporaryDirectory() as tmp:
            root=Path(tmp).absolute()
            inputs=root/"inputs";inputs.mkdir()
            archive=root/"archive.json";archive.write_bytes(b"fixture")
            parent=root/"parent.json"
            for month,dates in groups.items():
                y,m=map(int,month.split("-"))
                raw=fixture(month=f"民國{y-1911}年{m}月",
                    data=[[d[5:].replace("-","/"),"100","120"] for d in dates])
                (inputs/(month+".csv")).write_bytes(raw)
            with patch.object(v.h.g,"gate",return_value=ref):
                original=v.h.run(root,archive,inputs)
                self.assertEqual(original["pilot_reference_dates"],46)
                self.assertEqual(original["pilot_matched_dates"],0)
                raw=json.dumps(original,ensure_ascii=False).encode("utf-8")
                parent.write_bytes(raw)
                with patch.object(v,"PARENT_SHA",v.p.sha(raw)):
                    result=v.run(root,archive,inputs,parent)
                    self.assertEqual(result["status"],"V110I_MONTH_CONTEXT_RESEARCH_COMPLETE")
                    self.assertEqual(result["pilot_matched_dates"],46)
                    self.assertEqual(result["date_matched_months"],3)
                    self.assertEqual(result["sector_price_rows_admitted"],0)
                    self.assertEqual(result["sector_total_return_rows_admitted"],0)
                    self.assertEqual(result["model_release"],"BLOCKED")
                    with (inputs/"2021-11.csv").open("ab") as fp:
                        fp.write(b"\n")
                    with self.assertRaisesRegex(ValueError,"V110H_REPLAY_PARITY"):
                        v.run(root,archive,inputs,parent)
                with self.assertRaisesRegex(ValueError,"V110H_PARENT_SHA"):
                    v.run(root,archive,inputs,parent)

if __name__=="__main__":unittest.main()
