import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from scripts import v110_tpex_monthly_history_inventory as j
from tests.test_v110_tpex_month_context_parser import fixture

CAL=["2021-11-23","2021-11-24","2021-12-01","2021-12-02"]

class Inventory(unittest.TestCase):
    def test_plan(self):
        self.assertEqual(j.plan(CAL),{"2021-11":2,"2021-12":2})
        with self.assertRaisesRegex(ValueError,"CALENDAR"):
            j.plan(CAL[::-1])

    def test_resume_and_new_month(self):
        with TemporaryDirectory() as tmp:
            root=Path(tmp)
            raw=fixture(data=[["11/23","100","120"],["11/24","102","122"]])
            (root/"2021-11.csv").write_bytes(raw)
            pilot=j.i.parse(raw,"2021-11",CAL)
            a=j.inventory(root,CAL,{"2021-11":pilot})
            self.assertEqual(a["missing_months"],["2021-12"])
            self.assertEqual(a["candidate_complete_dates"],2)
            (root/"2021-12.csv").write_bytes(fixture(month="民國110年12月",
                data=[["12/01","103","123"],["12/02","104","124"]]))
            b=j.inventory(root,CAL,{"2021-11":pilot})
            self.assertEqual(b["candidate_complete_dates"],4)
            self.assertEqual(b["candidate_complete_months"],2)
            self.assertEqual(b["missing_months"],[])
            self.assertEqual(len(b["schema_groups"]),1)
            self.assertEqual((root/"2021-11.csv").read_bytes(),raw)

    def test_unknown_value_review(self):
        with TemporaryDirectory() as tmp:
            root=Path(tmp)
            (root/"2021-11.csv").write_bytes(fixture(data=[["11/23","100","120"],["11/24","","--"]]))
            r=j.inventory(root,CAL,{})
            self.assertEqual(r["matched_dates_observed"],2)
            self.assertEqual(r["candidate_complete_dates"],0)
            self.assertEqual(r["source_review_months"],["2021-11"])

    def test_pilot_changed(self):
        with TemporaryDirectory() as tmp:
            root=Path(tmp)
            raw=fixture()
            pilot=j.i.parse(raw,"2021-11",CAL)
            (root/"2021-11.csv").write_bytes(raw+b"\n")
            with self.assertRaisesRegex(ValueError,"PILOT_BYTES"):
                j.inventory(root,CAL,{"2021-11":pilot})

    def test_unexpected_file(self):
        with TemporaryDirectory() as tmp:
            root=Path(tmp)
            (root/"2022-01.csv").write_bytes(b"data")
            with self.assertRaisesRegex(ValueError,"UNEXPECTED_CSV_MONTH"):
                j.inventory(root,CAL,{})

if __name__=="__main__":unittest.main()
