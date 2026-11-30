import unittest
from scripts.v51_issuer_cash_batch import SPECS, TARGETS, parse, summarize, receipt
from datetime import datetime, timezone

def html(sid, row=None, duplicate=False):
    _,h,r,*_=SPECS[sid]
    def tr(v):
        return "<tr>"+"".join("<td>"+s+"</td>" for s in v)+"</tr>"
    return ("<table>"+tr(h)+tr(row or r)+(tr(row or r) if duplicate else "")+"</table>").encode()

class Batch(unittest.TestCase):
    def test_two_schemas(self):
        rows=[parse(s,html(s)) for s in SPECS]
        self.assertEqual({r["stock_id"]:r["cash_ntd_per_share"] for r in rows},{"3045":"4.3","2357":"15.00"})
        out=summarize(rows,{},0)
        self.assertEqual(len(TARGETS),24)
        self.assertEqual(len(out["remaining_priority_events"]),22)
        self.assertEqual(out["approved_training_rows"],0)

    def test_duplicate_and_changed_value(self):
        for sid in SPECS:
            with self.assertRaises(ValueError):
                parse(sid,html(sid,duplicate=True))
            r=list(SPECS[sid][2]);r[SPECS[sid][4]]="99"
            with self.assertRaises(ValueError):
                parse(sid,html(sid,r))

    def test_receipt_and_duplicate_roster(self):
        raw=html("3045")
        r=receipt("3045",raw,datetime.now(timezone.utc).isoformat())
        self.assertEqual(r["raw_size_bytes"],len(raw))
        v=parse("3045",raw)
        with self.assertRaises(ValueError):
            summarize([v,v],{},0)
        with self.assertRaises(ValueError):
            receipt("3045",raw,"2099-01-01T00:00:00+00:00")
