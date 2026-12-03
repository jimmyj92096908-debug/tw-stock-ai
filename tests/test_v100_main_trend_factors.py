import unittest
from datetime import date,timedelta
from decimal import Decimal as D
from scripts import v100_main_trend_factors as v

def fixture(n=180):
    start=date(2024,1,1)
    cal=[]
    for i in range(400):
        d=start+timedelta(days=i)
        if d.weekday()<5:
            cal.append(d.isoformat())
    rows=[{"date":d,"open":100+i,"high":101+i,"low":99+i,
           "close":100+i,"volume":1000} for i,d in enumerate(cal[:n])]
    return cal,rows

def run(cal,rows,**kw):
    return v.analyze(cal,rows,as_of=rows[-1]["date"],**kw)

class MainTrend(unittest.TestCase):
    def test_daily_ma_and_slope(self):
        c,r=fixture(125)
        f=run(c,r)["fields"]
        self.assertAlmostEqual(float(f["ma120_gap"]),224/164.5-1)
        self.assertAlmostEqual(float(f["ma120_slope5"]),164.5/159.5-1)
    def test_daily_warmup(self):
        c,r=fixture(120)
        f=run(c,r)["fields"]
        self.assertIsNotNone(f["ma120_gap"])
        self.assertIsNone(f["ma120_slope5"])
        self.assertIsNone(run(c,r[:-1])["fields"]["ma120_gap"])
    def test_week_partial_excluded(self):
        c,r=fixture(53)
        a=run(c,r)
        self.assertEqual(a["completed_weeks"],9)
        self.assertEqual(a["last_completed_week"],c[49])
        self.assertIsNone(a["fields"]["week_ma10_gap"])
        b=run(c,r[:50])
        self.assertEqual(a["last_completed_week"],b["last_completed_week"])
    def test_week_completed_and_terminal_unknown(self):
        c,r=fixture(55)
        a=run(c,r)
        self.assertEqual(a["completed_weeks"],10)
        self.assertEqual(a["last_completed_week"],c[54])
        self.assertIsNotNone(a["fields"]["week_ma10_gap"])
        self.assertIsNone(a["fields"]["week_ma10_slope1"])
        self.assertEqual(run(c[:55],r)["completed_weeks"],9)
    def test_week30_and_holiday(self):
        c,r=fixture(160)
        self.assertIsNotNone(run(c,r)["fields"]["week_ma30_slope1"])
        # Scheduled Thursday is last session when Friday is a holiday.
        del c[54];del r[54]
        a=run(c,r[:54])
        self.assertEqual(a["last_completed_week"],c[53])
    def test_week_start_partial(self):
        c,r=fixture(60)
        a=run(c,r[8:])
        self.assertEqual(a["completed_weeks"],10)
    def test_dmi_up_and_down(self):
        c,r=fixture(40)
        f=run(c,r)["fields"]
        self.assertEqual(D(f["adx14"]),100)
        self.assertEqual(D(f["di_minus14"]),0)
        self.assertGreater(D(f["di_plus14"]),0)
        for i,b in enumerate(r):
            p=200-i
            b.update(open=p,close=p,high=p+1,low=p-1)
        f=run(c,r)["fields"]
        self.assertEqual(D(f["adx14"]),100)
        self.assertEqual(D(f["di_plus14"]),0)
        self.assertGreater(D(f["di_minus14"]),0)
    def test_dmi_warmup_flat(self):
        c,r=fixture(28)
        self.assertIsNone(run(c,r[:27])["fields"]["adx14"])
        self.assertIsNone(run(c,r[:14])["fields"]["di_plus14"])
        for b in r:
            b.update(open=100,high=100,low=100,close=100)
        f=run(c,r)["fields"]
        self.assertEqual([D(f[k]) for k in ("di_plus14","di_minus14","adx14")],[0,0,0])
    def test_obv_missing_and_zero(self):
        c,r=fixture(70)
        self.assertEqual(D(run(c,r)["fields"]["obv_change20_over_volume"]),1)
        r[-1]["volume"]=None
        self.assertIsNone(run(c,r)["fields"]["obv_change20_over_volume"])
        for b in r:
            b["volume"]=0
        self.assertIsNone(run(c,r)["fields"]["obv_change60_over_volume"])
    def test_contraction(self):
        c,r=fixture(30)
        for i,b in enumerate(r):
            w=(20,10,5)[i//10]
            b.update(open=100,close=100,high=100+w,low=100-w,volume=w*100)
        a=run(c,r)
        self.assertTrue(a["vcp_like_contraction_candidate"])
        self.assertEqual(D(a["fields"]["range_contraction_recent_prior"]),D(".5"))
        r[-1]["volume"]=None
        self.assertIsNone(run(c,r)["vcp_like_contraction_candidate"])
    def test_relative_strength_exact_path(self):
        c,r=fixture(125)
        ref=[{"date":b["date"],"close":100} for b in r]
        f=run(c,r,market_reference=ref,sector_reference=r)["fields"]
        self.assertAlmostEqual(float(f["rs_market120"]),224/104-1)
        self.assertEqual(D(f["rs_sector60"]),0)
        del ref[-40]
        f=run(c,r,market_reference=ref)["fields"]
        self.assertIsNotNone(f["rs_market20"])
        self.assertIsNone(f["rs_market60"])
        self.assertIsNone(f["rs_market120"])
    def test_benchmark_reject_future_duplicate(self):
        c,r=fixture(40)
        for ref in ([r[-1],r[-1]],[{"date":c[40],"close":100}]):
            with self.assertRaisesRegex(ValueError,"BENCHMARK_SCOPE"):
                run(c,r,market_reference=ref)
    def test_calendar_and_prefix(self):
        c,r=fixture(130)
        with self.assertRaisesRegex(ValueError,"MISSING_OR_EXTRA_SESSION"):
            run(c,r[:10]+r[11:])
        with self.assertRaisesRegex(ValueError,"AS_OF"):
            v.analyze(c,r,as_of=c[120])
        a=run(c,r[:125])
        r[-1].update(high=900,close=800)
        self.assertEqual(a,run(c,r[:125]))
    def test_no_false_release(self):
        c,r=fixture()
        a=run(c,r)
        self.assertEqual(len(a["fields"]),24)
        self.assertEqual(len(a["missing_fields"]),6)
        self.assertFalse(a["trade_authorized"])
        self.assertFalse(a["benchmark_basis_verified"])
        self.assertFalse(a["cross_sectional_rank_computed"])
        self.assertEqual(a["model_release"],"BLOCKED")

if __name__=="__main__":
    unittest.main()
