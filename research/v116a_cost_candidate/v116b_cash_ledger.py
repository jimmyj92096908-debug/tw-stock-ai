"""V116B isolated synthetic execution ledger; no broker or market connection.
V116A cost convention; explicit reference prices with one scenario adjustment.
T+2 sale proceeds and cent rounding are assumptions, not broker evidence.
"""
from dataclasses import asdict
from datetime import date
from v116a_cost_candidate import charge, scenario_price, SCENARIOS


def require(ok, code):
    if not ok:
        raise ValueError(code)


def positive(x):
    return type(x) is int and 0 < x <= 10**12


def stock_id(x):
    return type(x) is str and len(x) == 4 and x.isascii() and x.isdigit() and x not in ('1589', '1808')


def replay(sessions, fills, marks, initial, bps, actions=()):
    """Synthetic only: chronological hypothetical executions, explicit close marks.
    Buys require available cash and, for additions, profit after hypothetical
    liquidation costs. Sell cost basis is allocated pro-rata, residual retained.
    Missing marks or corporate-action exposure stop the entire replay.
    No fixed holding deadline; open positions are retained at the final mark.
    """
    require(positive(initial) and type(bps) is int and bps in SCENARIOS, 'BOOK_SCOPE')
    require(type(sessions) is list and 0 < len(sessions) <= 3000 and
            sessions == sorted(set(sessions)) and
            all(date.fromisoformat(d).isoformat() == d for d in sessions), 'CALENDAR')
    require(type(fills) is list and len(fills) <= 10000, 'FILL_SCOPE')
    indexes = {d:i for i,d in enumerate(sessions)}
    groups = {}; prev = (-1, -1); seen = set()
    for f in fills:
        require(type(f) is dict and set(f) == {'id','date','sequence','stock_id','side','lot','shares','reference_cents','signal_date'}, 'FILL_SCHEMA')
        require(type(f['id']) is str and 0 < len(f['id']) <= 128 and f['id'] not in seen and
                stock_id(f['stock_id']) and f['date'] in indexes and f['signal_date'] in indexes and
                indexes[f['signal_date']] < indexes[f['date']] and
                positive(f['sequence']), 'FILL_ID_TIME')
        key = (indexes[f['date']], f['sequence'])
        require(key > prev, 'FILL_ORDER'); prev = key; seen.add(f['id'])
        price = scenario_price(f['reference_cents'], f['side'], bps)
        cost = charge(price, f['shares'], f['side'], f['lot'])
        groups.setdefault(f['date'], []).append((f, price, cost))
    require(type(marks) is dict and set(marks) == set(sessions), 'MARK_CALENDAR')
    actions = set(actions)
    require(all(type(z) is tuple and len(z) == 2 and z[0] in indexes and stock_id(z[1]) for z in actions), 'ACTION_SCOPE')
    cash = initial; pending = []; positions = {}; realized = 0; events = []; curve = []
    for i, day in enumerate(sessions):
        cash += sum(v for due,v in pending if due == i)
        pending = [(due,v) for due,v in pending if due > i]
        require(not any((day,s) in actions for s,l in positions), 'CORPORATE_ACTION_REVIEW')
        for f,price,cost in groups.get(day, []):
            sid=f['stock_id']; lot=f['lot']; k=(sid,lot); q=f['shares']; side=f['side']
            require((day,sid) not in actions, 'CORPORATE_ACTION_REVIEW')
            held,basis=positions.get(k,(0,0)); reason=None; pnl=None; allocated=None
            if side == 'BUY':
                # Assess all existing lots of this stock, not just the new lot.
                existing = [(l,h,b) for (s,l),(h,b) in positions.items() if s == sid]
                if existing:
                    liquidation = sum(charge(scenario_price(f['reference_cents'],'SELL',bps),h,'SELL',l).cash_delta_cents for l,h,b in existing)
                    if liquidation <= sum(b for l,h,b in existing):
                        reason='REJECT_LOSS_ADD'
                if reason is None and cash + cost.cash_delta_cents < 0:
                    reason='REJECT_CASH'
                if reason is None:
                    cash += cost.cash_delta_cents
                    positions[k]=(held+q,basis-cost.cash_delta_cents)
                    # Same-lot holdings must remain valid for future liquidation.
                    if lot == 'ODD' and held+q >= 1000:
                        raise ValueError('ODD_AGGREGATION_REVIEW')
            else:
                if q > held: reason='REJECT_SHARES'
                elif cost.cash_delta_cents <= 0: reason='REJECT_NONPOSITIVE_PROCEEDS'
                else:
                    allocated = basis if q == held else basis*q//held
                    pnl=cost.cash_delta_cents-allocated; realized+=pnl
                    pending.append((i+2,cost.cash_delta_cents))
                    if q == held: del positions[k]
                    else: positions[k]=(held-q,basis-allocated)
            events.append({'id':f['id'],'date':day,'stock_id':sid,'side':side,'lot':lot,'shares':q,
                           'status':reason or 'SIM_FILL','scenario_fill_cents':price,
                           'candidate_cost':asdict(cost),'booked_cash_delta_cents':cost.cash_delta_cents if reason is None else 0,
                           'allocated_basis_cents':allocated,'realized_pnl_cents':pnl})
        daymarks=marks[day]; require(type(daymarks) is dict,'MARK_SCHEMA')
        require(all(s in daymarks and positive(daymarks[s]) for s,l in positions),'MISSING_MARK')
        value=sum(h*daymarks[s] for (s,l),(h,b) in positions.items())
        basis=sum(b for h,b in positions.values()); receivable=sum(v for due,v in pending)
        equity=cash+receivable+value; unrealized=value-basis
        require(cash>=0 and receivable>=0 and all(h>0 and b>=0 for h,b in positions.values()) and
                equity==initial+realized+unrealized,'CASH_CONSERVATION')
        curve.append({'date':day,'cash_cents':cash,'receivable_cents':receivable,'market_value_cents':value,
                      'basis_cents':basis,'equity_cents':equity,'realized_pnl_cents':realized,'unrealized_pnl_cents':unrealized})
    require(len(events)==len(fills),'EVENT_CONSERVATION')
    return {'status':'V116B_SYNTHETIC_LEDGER_COMPLETE','synthetic_only':True,'bps':bps,'initial_cents':initial,
            'events':events,'curve':curve,'open_positions':[{'stock_id':s,'lot':l,'shares':h,'basis_cents':b} for (s,l),(h,b) in sorted(positions.items())],
            'settlement_delay_sessions_assumed':2,'actual_fills':0,'broker_rules_verified':False,
            'real_market_ledger_verified':False,'profitability_verified':False,'trade_authorized':False,'model_release':'BLOCKED'}
