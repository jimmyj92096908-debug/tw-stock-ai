import random
import unittest
from v116b_cash_ledger import replay
from v116a_cost_candidate import charge, scenario_price

D=['2000-01-01','2000-01-02','2000-01-03','2000-01-04','2000-01-05','2000-01-06']
def fill(i,seq,side,q,p=10000,lot='ROUND',sid='2330'):
    return dict(id=f'{i}-{seq}',date=D[i],sequence=seq,stock_id=sid,side=side,lot=lot,shares=q,reference_cents=p,signal_date=D[i-1])
def book(fills,initial=100_000_000,bps=5,marks=None,actions=()):
    return replay(D,fills,marks if marks is not None else {d:{'2330':12000,'2317':12000} for d in D},initial,bps,actions)

class Ledger(unittest.TestCase):
    def test_round_trip_and_settlement(self):
        r=book([fill(1,1,'BUY',1000),fill(2,1,'SELL',1000,12000)])
        b=charge(10005,1000,'BUY','ROUND'); s=charge(11994,1000,'SELL','ROUND')
        self.assertEqual(r['curve'][2]['receivable_cents'],s.cash_delta_cents)
        self.assertEqual(r['curve'][3]['cash_cents'],100_000_000+b.cash_delta_cents)
        self.assertEqual(r['curve'][4]['cash_cents'],100_000_000+b.cash_delta_cents+s.cash_delta_cents)
        self.assertEqual(r['curve'][-1]['realized_pnl_cents'],b.cash_delta_cents+s.cash_delta_cents)
    def test_partial_basis_and_minimum(self):
        r=book([fill(1,1,'BUY',9,200,'ODD'),fill(2,1,'SELL',4,300,'ODD'),fill(3,1,'SELL',5,300,'ODD')])
        e=r['events']; self.assertEqual(sum(z['allocated_basis_cents'] for z in e[1:]),-e[0]['booked_cash_delta_cents'])
        self.assertEqual([z['candidate_cost']['fee_cents'] for z in e],[100,100,100]); self.assertEqual(r['open_positions'],[])
    def test_no_cash_reuse_before_settlement(self):
        b=charge(10005,1000,'BUY','ROUND'); r=book([fill(1,1,'BUY',1000),fill(2,1,'SELL',1000,12000),fill(3,1,'BUY',1000)],initial=-b.cash_delta_cents)
        self.assertEqual(r['events'][-1]['status'],'REJECT_CASH')
    def test_oversell(self):
        r=book([fill(1,1,'SELL',1000)]);self.assertEqual(r['events'][0]['status'],'REJECT_SHARES');self.assertEqual(r['curve'][-1]['equity_cents'],100_000_000)
    def test_loss_add_and_profit_add(self):
        r=book([fill(1,1,'BUY',1000),fill(2,1,'BUY',1000,9900),fill(3,1,'BUY',1000,12000)])
        self.assertEqual([e['status'] for e in r['events']],['SIM_FILL','REJECT_LOSS_ADD','SIM_FILL']);self.assertEqual(r['open_positions'][0]['shares'],2000)
    def test_missing_mark_and_action(self):
        m={d:{'2330':12000} for d in D};m[D[2]]={}
        with self.assertRaisesRegex(ValueError,'MISSING_MARK'):book([fill(1,1,'BUY',1000)],marks=m)
        with self.assertRaisesRegex(ValueError,'CORPORATE_ACTION_REVIEW'):book([fill(1,1,'BUY',1000)],actions=[(D[2],'2330')])
    def test_exclusions_and_no_lookahead(self):
        for sid in ('1589','1808'):
            with self.assertRaises(ValueError):book([fill(1,1,'BUY',1000,sid=sid)])
        f=fill(1,1,'BUY',1000);f['signal_date']=D[1]
        with self.assertRaises(ValueError):book([f])
    def test_duplicate_and_order(self):
        f=fill(1,1,'BUY',1000)
        for fs in ([f,f],[fill(2,1,'BUY',1000),f]):
            with self.assertRaises(ValueError):book(fs)
    def test_odd_aggregation_abstains(self):
        with self.assertRaisesRegex(ValueError,'ODD_AGGREGATION_REVIEW'):
            book([fill(1,1,'BUY',600,10000,'ODD'),fill(2,1,'BUY',600,12000,'ODD')])
    def test_nonpositive_sale(self):
        r=book([fill(1,1,'BUY',1,200,'ODD'),fill(2,1,'SELL',1,10,'ODD')]);self.assertEqual(r['events'][-1]['status'],'REJECT_NONPOSITIVE_PROCEEDS');self.assertEqual(r['open_positions'][0]['shares'],1)
    def test_seeded_differential(self):
        rng=random.Random(11602)
        for _ in range(1000):
            p=rng.randint(1000,100000); q=rng.randint(2,999); n=rng.randint(1,q-1); bps=rng.choice([5,10,25]); s=rng.randint(1000,100000)
            r=book([fill(1,1,'BUY',q,p,'ODD'),fill(2,1,'SELL',n,s,'ODD'),fill(3,1,'SELL',q-n,s,'ODD')],initial=10**12,bps=bps)
            expected=sum(charge(scenario_price(price,side,bps),qty,side,'ODD').cash_delta_cents for price,side,qty in [(p,'BUY',q),(s,'SELL',n),(s,'SELL',q-n)])
            self.assertEqual(r['curve'][-1]['equity_cents'],10**12+expected)
            self.assertEqual(r['curve'][-1]['realized_pnl_cents'],expected)
            self.assertTrue(all(z['cash_cents']>=0 and z['equity_cents']==10**12+z['realized_pnl_cents']+z['unrealized_pnl_cents'] for z in r['curve']))
    def test_no_forced_exit_and_release(self):
        r=book([fill(1,1,'BUY',1000)]);self.assertEqual(r['open_positions'][0]['shares'],1000);self.assertFalse(r['trade_authorized']);self.assertEqual(r['model_release'],'BLOCKED');self.assertEqual(r['actual_fills'],0)

if __name__=='__main__':unittest.main(verbosity=2)
