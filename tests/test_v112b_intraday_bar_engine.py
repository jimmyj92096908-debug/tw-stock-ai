from datetime import date,datetime,timedelta
from decimal import Decimal
import unittest
from scripts import v112b_intraday_bar_engine as b

DAY=date(2026,12,7)
START=datetime(2026,12,7,9,tzinfo=b.TZ)
def tick(seconds,serial,price,size=1,symbol="2330"):
    return b.Trade(symbol,START+timedelta(seconds=seconds),serial,Decimal(str(price)),size)
def feed(engine,trade,delay=1):
    engine.ingest(trade,trade.exchange_time+timedelta(seconds=delay))

class IntradayBars(unittest.TestCase):
    def test_ohlcv_and_all_periods(self):
        x=b.Bars("2330",DAY,START)
        for args in ((1,1,100,2),(10,2,105,3),(20,3,98,4),(50,4,102,5)):
            feed(x,tick(*args))
        z=x.snapshot()
        self.assertEqual(len(z["forming"]),4)
        for row in z["forming"]:
            self.assertEqual(tuple(row[k] for k in ("open","high","low","close")),(100,105,98,102))
            self.assertEqual(row["volume_observed_units"],14)
            self.assertEqual(row["trade_count"],4)
        x.advance(START+timedelta(seconds=70))
        self.assertEqual(len(x.closed),1)
        self.assertFalse(x.closed[0]["session_continuity_verified"])

    def test_no_synthetic_empty_bars_and_watermark(self):
        x=b.Bars("2330",DAY,START)
        feed(x,tick(1,1,100))
        x.advance(START+timedelta(seconds=69))
        self.assertEqual(len(x.closed),0)
        x.advance(START+timedelta(seconds=70))
        feed(x,tick(181,2,110))
        x.advance(START+timedelta(seconds=250))
        minutes=[r for r in x.closed if r["period_minutes"]==1]
        self.assertEqual([r["start"].minute for r in minutes],[0,3])
        self.assertEqual(x.snapshot()["empty_bars_synthesized"],0)

    def test_partial_subscription_and_short_session_tail(self):
        x=b.Bars("2330",DAY,START+timedelta(hours=4,minutes=15))
        feed(x,tick(4*3600+16*60,1,100))
        z=x.snapshot()["forming"]
        hourly=next(r for r in z if r["period_minutes"]==60)
        self.assertTrue(hourly["connected_after_bucket_start"])
        self.assertTrue(hourly["short_session_tail"])
        self.assertEqual(hourly["end"].hour,13)
        self.assertEqual(hourly["end"].minute,30)

    def test_closing_boundary_separate(self):
        x=b.Bars("2330",DAY,START)
        feed(x,tick(16199,1,100,2))
        feed(x,tick(16200,2,105,3))
        x.advance(START+timedelta(seconds=16210))
        z=x.snapshot()
        self.assertEqual(len(z["closing_boundary"]),1)
        self.assertEqual(z["closing_boundary"][0]["price"],105)
        self.assertTrue(all(r["close"]==100 and r["volume_observed_units"]==2 for r in z["finalized"]))
        self.assertEqual(len(z["forming"]),0)

    def test_reject_duplicates_stale_and_wrong_symbol_without_mutation(self):
        x=b.Bars("2330",DAY,START)
        feed(x,tick(1,1,100))
        before=x.snapshot()
        for t,delay in ((tick(2,1,100),1),(tick(3,2,100),11),(tick(4,2,100,symbol="2317"),1)):
            with self.assertRaises(ValueError):feed(x,t,delay)
            self.assertEqual(x.snapshot(),before)

    def test_interrupt_and_clock_regression(self):
        x=b.Bars("2330",DAY,START)
        feed(x,tick(1,1,100))
        with self.assertRaisesRegex(ValueError,"CLOCK_REGRESSION"):x.advance(START)
        x.interrupt()
        with self.assertRaisesRegex(ValueError,"STREAM_INTERRUPTED"):feed(x,tick(2,2,101))
        self.assertTrue(x.snapshot()["interrupted"])
        self.assertFalse(x.snapshot()["trade_authorized"])

    def test_session_and_fields_validation(self):
        for symbol in ("1589","1808","abc","１２３４"):
            with self.assertRaises(ValueError):b.Bars(symbol,DAY,START)
        with self.assertRaises(ValueError):b.Bars("2330",date(2026,12,5),START)
        x=b.Bars("2330",DAY,START)
        for t in (tick(1,0,100),tick(1,1,0),tick(1,1,100,0),tick(16201,1,100)):
            with self.assertRaises(ValueError):feed(x,t)
        self.assertEqual(x.snapshot()["forming"],[])

if __name__=="__main__":unittest.main()
