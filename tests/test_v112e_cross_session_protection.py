from datetime import date,datetime,time,timedelta
from decimal import Decimal
import unittest
from scripts import v112e_cross_session_protection as e
from tests.test_v112c_intraday_stream_bridge import frame

CAL=[]
day=date(2025,1,2)
while len(CAL)<220:
    if day.weekday()<5:CAL.append(day)
    day+=timedelta(days=1)
I=e.WARMUP
def row(i,o=100,h=101,l=99,c=100):
    return {"date":CAL[i].isoformat(),"open":str(o),"high":str(h),"low":str(l),"close":str(c),
        "assumed_fillable":True}
def at(i,h=14,m=0):
    return datetime.combine(CAL[i],time(h,m),e.b.TZ)
def fixture(policy="atr3"):
    return e.Protection(CAL,[row(i) for i in range(I)],CAL[I],100,90,102,policy)
def settle(x,i,bar=None):
    x.settle(row(i) if bar is None else bar,at(i),at(i),comparable_basis_declared=True)

class CrossSession(unittest.TestCase):
    def test_exact_v99_parity_and_next_session(self):
        for policy in e.POLICIES:
            x=fixture(policy)
            rows=[row(i) for i in range(I)]
            for i in range(I,I+5):
                o=100+2*(i-I)
                z=row(i,o,o+1,o-1,o)
                rows.append(z);settle(x,i,z)
                old=e.trail.simulate([d.isoformat() for d in CAL],rows,
                    signal_date=CAL[I-1].isoformat(),end_date=CAL[i].isoformat(),
                    initial_stop=90,entry_cap=110,policy=policy)
                self.assertEqual(old["status"],"OPEN_CENSORED")
                self.assertEqual(x.stop,Decimal(old["next_stop"]))
                plan=x.next_plan(at(i))
                self.assertEqual(plan.reference_date,CAL[i])
                self.assertEqual(plan.session_date,CAL[i+1])
                self.assertEqual(plan.stop,x.stop)

    def test_no_fixed_deadline_and_no_stop_reduction(self):
        x=fixture()
        old=x.stop
        for i in range(I,I+25):
            settle(x,i)
            self.assertGreaterEqual(x.stop,old)
            old=x.stop
        self.assertEqual(x.report()["settled_sessions"],25)
        self.assertTrue(x.report()["no_fixed_holding_deadline"])
        self.assertEqual(x.next_plan(at(I+24)).session_date,CAL[I+25])

    def test_new_high_only_affects_next_session(self):
        x=fixture()
        settle(x,I,row(I,100,120,99,118))
        self.assertIsNone(x.review)
        self.assertGreater(x.stop,Decimal(99))
        self.assertEqual(x.log[-1]["active_stop"],"90")
        before=x.stop
        settle(x,I+1,row(I+1,110,121,100,120))
        self.assertEqual(x.review["reason"],"DAILY_STOP_LEVEL_OBSERVED")
        self.assertEqual(x.stop,before)
        with self.assertRaisesRegex(ValueError,"MANUAL_REVIEW_LATCHED"):x.next_plan(at(I+1))

    def test_missing_session_and_availability_fail_closed(self):
        for mode in ("missing","early","future","basis"):
            x=fixture()
            r=row(I+1) if mode=="missing" else row(I)
            av=at(I,13,0) if mode=="early" else at(I,15) if mode=="future" else at(I)
            with self.assertRaises(ValueError):
                x.settle(r,av,at(I),comparable_basis_declared=mode!="basis")
            self.assertEqual(x.report()["status"],"MANUAL_REVIEW_REQUIRED")
            self.assertEqual(x.report()["settled_sessions"],0)
            with self.assertRaisesRegex(ValueError,"MANUAL_REVIEW_LATCHED"):settle(x,I)

    def test_intraday_latch_survives_daily_bar(self):
        x=fixture();settle(x,I)
        m=e.d.Monitor(x.next_plan(at(I)))
        now=at(I+1,9,0)
        m.receive(frame("authenticated",{}),now)
        m.receive(frame("subscribed",{"id":"test","channel":"trades","symbol":"2330"}),now)
        t=now+timedelta(seconds=1)
        data={"symbol":"2330","type":"EQUITY","exchange":"TWSE","market":"TSE",
            "time":int(t.timestamp()*1000000),"serial":1,"price":90,"size":10,"volume":10}
        m.receive(frame("data",data,channel="trades",id="test"),t+timedelta(seconds=1))
        x.observe_monitor(m)
        self.assertEqual(x.review["reason"],"INTRADAY_STOP_OBSERVED")
        with self.assertRaisesRegex(ValueError,"MANUAL_REVIEW_LATCHED"):settle(x,I+1)
        self.assertEqual(x.report()["orders_submitted"],0)
        self.assertFalse(x.report()["position_verified"])

    def test_confirmed_swing_requires_right_bars(self):
        x=fixture("swing_low")
        for j,(o,h,l,c) in enumerate(((100,103,99,102),(102,107,101,106),
            (106,110,105,108),(108,109,98,102),(102,108,101,107),
            (107,111,105,110),(110,114,109,113))):
            settle(x,I+j,row(I+j,o,h,l,c))
            if j<6:self.assertEqual(x.stop,90)
        self.assertEqual(x.stop,98)

    def test_scope_and_time(self):
        x=fixture()
        with self.assertRaisesRegex(ValueError,"NO_NEXT_SESSION_PLAN"):x.next_plan(at(I))
        settle(x,I)
        with self.assertRaisesRegex(ValueError,"PLAN_TIME_SCOPE"):x.next_plan(at(I,13,0))
        with self.assertRaisesRegex(ValueError,"PLAN_TIME_SCOPE"):x.next_plan(at(I+2))
        m=e.d.Monitor(e.d.Plan("2330",CAL[I],CAL[I+1],102,80,True))
        with self.assertRaisesRegex(ValueError,"MONITOR_PLAN_PARITY"):x.observe_monitor(m)

if __name__=="__main__":unittest.main()
