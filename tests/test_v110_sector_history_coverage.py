import unittest
from datetime import date,timedelta
from decimal import Decimal
from scripts import v110_sector_history_coverage as v

def fixture(n=135):
    cal=[(date(2022,1,1)+timedelta(days=i)).isoformat() for i in range(n)]
    labels=sorted(v.a.LABELS-v.d.EXCLUDED)[:12]
    idx={d:Decimal(100+i) for i,d in enumerate(cal)}
    records={d:{k:Decimal(100+i*(j+1)) for j,k in enumerate(labels)} for i,d in enumerate(cal)}
    return cal,idx,records

class Coverage(unittest.TestCase):
    def test_gap_and_isolated_tail(self):
        cal,idx,records=fixture(7)
        records={d:records[d] for d in (cal[0],cal[1],cal[3],cal[4],cal[6])}
        r=v.coverage(cal,records)
        self.assertEqual(r["missing_dates"],[cal[2],cal[5]])
        self.assertEqual(r["contiguous_matched_prefix_sessions"],2)
        self.assertEqual(r["longest_contiguous_sessions"],2)
        self.assertEqual([x["sessions"] for x in r["matched_runs"]],[2,2,1])
        self.assertEqual(r["latest_matched_date"],cal[-1])

    def test_empty(self):
        cal,idx,_=fixture(2)
        r=v.analyze(cal,idx,{})
        self.assertEqual(r["remaining_dates"],2)
        self.assertEqual(r["longest_contiguous_sessions"],0)
        self.assertIsNone(r["latest_rank_date"])
        self.assertEqual(r["ranked_rows"],0)

    def test_warmup_and_rank_change(self):
        cal,idx,records=fixture()
        r=v.analyze(cal,idx,records)
        self.assertEqual(r["ranked_dates"],15)
        self.assertEqual(r["ranked_rows"],180)
        self.assertEqual(r["rank_change_rows"],120)
        self.assertEqual(r["latest_rank_date"],cal[-1])
        self.assertTrue(all(x["model_admitted"] is False and x["historical_available_at"] is None for x in r["latest_ranks"]))

    def test_no_gap_fill(self):
        cal,idx,records=fixture()
        del records[cal[65]]
        r=v.analyze(cal,idx,records)
        self.assertEqual(r["ranked_dates"],0)
        self.assertEqual(r["remaining_dates"],1)
        self.assertEqual(r["longest_contiguous_sessions"],69)

    def test_incremental_research(self):
        cal,idx,records=fixture()
        partial={d:records[d] for d in cal[:125]}
        old=v.analyze(cal,idx,partial)
        new=v.analyze(cal,idx,records)
        self.assertEqual(old["ranked_dates"],5)
        self.assertEqual(new["ranked_dates"],15)
        self.assertEqual(old["latest_rank_date"],cal[124])
        self.assertEqual(new["latest_rank_date"],cal[-1])
        self.assertEqual(old["remaining_dates"]-new["remaining_dates"],10)

    def test_bad_calendar(self):
        cal,idx,records=fixture(2)
        with self.assertRaisesRegex(ValueError,"CALENDAR"):
            v.coverage(cal[::-1],records)
        with self.assertRaisesRegex(ValueError,"CALENDAR"):
            v.coverage(cal,{**records,"2099-01-01":{}})

if __name__=="__main__":unittest.main()
