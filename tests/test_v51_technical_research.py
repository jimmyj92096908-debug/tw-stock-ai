import unittest
from datetime import date,timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
from scripts.v51_research_snapshot import write_snapshot
from scripts.v51_technical_research import Accumulator,analyze,FIELDS
from src.technical_indicators import compute_indicators

KEY="ab"*32
DAYS=[(date(2025,1,1)+timedelta(days=i)).isoformat() for i in range(250)]
def row(d,m="twse",s="2330",c=10000):
    return (m,s,d,f"{c},{c},{c},{c},1000")

class Research(unittest.TestCase):
    def test_full_windows_and_reset(self):
        a=Accumulator(DAYS)
        for d in DAYS:
            a.consume(row(d))
        a.flush()
        x=a.stats["twse"]
        self.assertEqual(x["available"]["ma240"],11)
        self.assertEqual(x["all_13_available"],11)
        self.assertEqual(x["latest_all_13_available"],1)
        b=Accumulator(DAYS)
        for i,d in enumerate(DAYS):
            if i!=120:
                b.consume(row(d))
        b.flush()
        x=b.stats["twse"]
        self.assertEqual(x["gap_resets"],1)
        self.assertEqual(x["segments"],2)
        self.assertEqual(x["available"]["ma240"],0)
        self.assertEqual(x["available"]["rsi14"],249-28)

    def test_prefix_indicators_ignore_future(self):
        rows=[{"market":"twse","stock_id":"2330","trade_date":d,"close":100+i,"high":102+i,"low":98+i,"volume":1000+i}
              for i,d in enumerate(DAYS)]
        full=compute_indicators(rows)
        self.assertEqual(full[:245],compute_indicators(rows[:245]))
        changed=[*rows[:245],*[dict(r,close=1,high=2,low=1) for r in rows[245:]]]
        self.assertEqual(full[:245],compute_indicators(changed)[:245])

    def test_authenticated_input_and_pinned_hash(self):
        with TemporaryDirectory() as root:
            p=Path(root)/"test.v51enc"
            rows=[row(DAYS[0],"tpex","3105"),*[row(d) for d in DAYS]]
            counts={"tpex":1,"twse":250}
            f=write_snapshot(p,KEY,rows,DAYS,counts)
            report=analyze(p,KEY,DAYS,counts,f["rows_sha256"])
            self.assertEqual(report["markets"]["twse"]["all_13_available"],11)
            self.assertEqual(report["approved_training_rows"],0)
            with self.assertRaises(ValueError):
                analyze(p,KEY,DAYS,counts,"0"*64)
            p.write_bytes(p.read_bytes()[:-1])
            with self.assertRaises(ValueError):
                analyze(p,KEY,DAYS,counts,f["rows_sha256"])
