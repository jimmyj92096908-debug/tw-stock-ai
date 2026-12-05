import random
import unittest
from decimal import Decimal, ROUND_CEILING
from v116a_cost_candidate import charge, scenario_price, SCENARIOS, MODEL_RELEASE

class CandidateTests(unittest.TestCase):
    def test_round_minimum(self):
        self.assertEqual(charge(100, 1000, 'BUY', 'ROUND').fee_cents, 2000)
    def test_odd_minimum(self):
        self.assertEqual(charge(100, 1, 'BUY', 'ODD').fee_cents, 100)
    def test_rate_and_tax(self):
        b = charge(10000, 1000, 'BUY', 'ROUND')
        s = charge(10000, 1000, 'SELL', 'ROUND')
        self.assertEqual((b.fee_cents, b.tax_cents, s.tax_cents), (14250, 0, 30000))
        self.assertEqual(b.cash_delta_cents+s.cash_delta_cents, -58500)
    def test_split_minimum(self):
        self.assertEqual(sum(charge(100, 1, 'BUY', 'ODD').fee_cents for _ in range(2)), 200)
        self.assertEqual(charge(100, 2, 'BUY', 'ODD').fee_cents, 100)
    def test_invalid(self):
        for args in [(True,1,'BUY','ODD'),(100,True,'BUY','ODD'),(0,1,'BUY','ODD'),(100,0,'BUY','ODD'),(100,1000,'BUY','ODD'),(100,999,'BUY','ROUND'),(100,1,'SHORT','ODD'),(100,1,'BUY','OTHER')]:
            with self.subTest(args=args), self.assertRaises(ValueError): charge(*args)
    def test_scenarios(self):
        self.assertEqual(SCENARIOS,(5,10,25))
        self.assertEqual([scenario_price(10000,'BUY',b) for b in SCENARIOS],[10005,10010,10025])
        self.assertEqual([scenario_price(10000,'SELL',b) for b in SCENARIOS],[9995,9990,9975])
        with self.assertRaises(ValueError): scenario_price(10000,'BUY',50)
        with self.assertRaises(ValueError): scenario_price(1,'SELL',5)
    def test_seeded_differential_and_cash_properties(self):
        rng=random.Random(11601)
        for _ in range(10000):
            p=rng.randint(1,10**8); lot=rng.choice(['ROUND','ODD'])
            q=rng.randint(1,999) if lot=='ODD' else 1000*rng.randint(1,1000)
            gross=p*q
            f=max(2000 if lot=='ROUND' else 100,int((Decimal(gross)*Decimal('0.001425')).to_integral_value(rounding=ROUND_CEILING)))
            t=int((Decimal(gross)*Decimal('0.003')).to_integral_value(rounding=ROUND_CEILING))
            b=charge(p,q,'BUY',lot);s=charge(p,q,'SELL',lot)
            self.assertEqual((b.fee_cents,s.fee_cents,s.tax_cents),(f,f,t))
            self.assertEqual(b.cash_delta_cents+s.cash_delta_cents,-2*f-t)
            self.assertEqual(b.cash_delta_cents,-gross-f)
            self.assertEqual(s.cash_delta_cents,gross-f-t)
            buys=[scenario_price(p,'BUY',z) for z in SCENARIOS]
            self.assertTrue(p<=buys[0]<=buys[1]<=buys[2])
            if p>1:
                sells=[scenario_price(p,'SELL',z) for z in SCENARIOS]
                self.assertTrue(p>=sells[0]>=sells[1]>=sells[2]>0)
    def test_release_blocked(self): self.assertEqual(MODEL_RELEASE,'BLOCKED')

if __name__=='__main__': unittest.main(verbosity=2)
