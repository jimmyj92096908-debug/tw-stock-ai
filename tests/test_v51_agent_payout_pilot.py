import unittest
from scripts.v51_agent_payout_pilot import parse, HEADER, SPECS
from tempfile import TemporaryDirectory
from pathlib import Path
from scripts.v51_agent_payout_pilot import batch

def html(row=None,name=None,duplicate=False):
    row=row or ("2023-06-30","4.76385498 元","2023-07-08","2023-07-03","2023-07-21","2023-07-04 ~ 2023-07-08")
    def tr(r):
        return "<tr>"+"".join("<td>"+v+"</td>" for v in r)+"</tr>"
    return ("<h2>"+(name or SPECS["3416"][0])+"</h2><table>"+tr(HEADER)+tr(row)+(tr(row) if duplicate else "")+"</table>").encode()
class Agent(unittest.TestCase):
    def test_precision_and_dates(self):
        x=parse("3416",html())
        self.assertEqual(x["cash_ntd_per_share"],"4.76385498")
        self.assertTrue(x["matches_exchange_at_six_decimal_truncation"])
        self.assertFalse(x["original_adjustment_announcement_verified"])
    def test_absent_wrong_identity_duplicate(self):
        for raw in (b"<html>No data</html>",html(name="Other"),html(duplicate=True)):
            with self.assertRaises(ValueError):
                parse("3416",raw)
    def test_invalid_dates_or_amount(self):
        for amount in ("0 元","--","4.76385498"):
            with self.assertRaises(ValueError):
                parse("3416",html(("2023-06-30",amount,"2023-07-08","2023-07-03","2023-07-21","2023-07-04 ~ 2023-07-08")))
        with self.assertRaises(ValueError):
            parse("3416",html(("2023-06-30","4 元","2023-07-08","2023-07-03","2023-07-01","2023-07-04 ~ 2023-07-08")))
    def test_missing_offline_not_zero(self):
        with TemporaryDirectory() as d:
            x=batch(Path(d))
            self.assertEqual(x["candidate_count"],0)
            self.assertEqual(len(x["unresolved"]),3)
            self.assertEqual(x["http_request_attempts"],0)
            self.assertEqual(x["approved_training_rows"],0)
