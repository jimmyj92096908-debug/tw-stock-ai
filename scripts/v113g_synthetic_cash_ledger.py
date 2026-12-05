"""V113G: deterministic synthetic cash ledger, not a trading engine.

Integer cents, long-only full shares, fixed horizon, independent market/horizon
books. Assumed fee, tax, slippage and T+2 session settlement are test conventions,
not verified broker rules. No real market, account or order access.
"""
import argparse
from datetime import date,timedelta
from fractions import Fraction
import hashlib
import json
import math
from pathlib import Path
import statistics

PARENT_SHA="46bd6bdc288ce68aa2b6c47c565c13c7b775fc19c130243c4e7717859dcd77ee"
INITIAL=100_000_000
MARKETS=("twse","tpex")
HORIZONS=(5,20)
BPS=(10,25,50)

def require(ok,msg):
    if not ok:raise ValueError(msg)

def canonical(obj):
    return json.dumps(obj,sort_keys=True,separators=(",",":"),allow_nan=False).encode("utf-8")

def digest(obj):
    return hashlib.sha256(canonical(obj)).hexdigest()

def ceildiv(n,d):
    return (n+d-1)//d

def positive_int(n):
    return type(n) is int and 0<n<=10**12

def valid_id(s):
    return type(s) is str and len(s)==4 and s.isascii() and s.isdigit() and s not in ("1589","1808")

def trade_cost(price,qty,bps,side):
    require(positive_int(price) and positive_int(qty) and type(bps) is int
        and bps in BPS and side in ("BUY","SELL"),"TRADE_INPUT")
    # Conservative cent rounding, not an exchange tick or actual fee schedule.
    fill=ceildiv(price*(10000+bps),10000) if side=="BUY" else price*(10000-bps)//10000
    require(fill>0,"FILL_PRICE")
    gross=fill*qty
    fee=ceildiv(gross*1425,1000000)
    tax=ceildiv(gross*3,1000) if side=="SELL" else 0
    cash=gross+fee if side=="BUY" else gross-fee-tax
    require(cash>0,"TRADE_CASH")
    return {"fill_cents":fill,"gross_cents":gross,"fee_cents":fee,
        "tax_cents":tax,"cash_cents":cash}

def metrics(initial,curve,closed):
    eq=[initial]+[r["equity_cents"] for r in curve]
    require(all(positive_int(x) or type(x) is int and x>0 for x in eq),"EQUITY")
    returns=[b/a-1 for a,b in zip(eq,eq[1:])]
    peak=initial;dd=0.
    for val in eq:
        peak=max(peak,val);dd=max(dd,1-val/peak)
    pnl=[r["pnl_cents"] for r in closed]
    gains=sum(x for x in pnl if x>0);losses=-sum(x for x in pnl if x<0)
    sd=statistics.stdev(returns) if len(returns)>1 else 0
    return {"net_return":eq[-1]/initial-1,"max_drawdown":dd,
        "win_rate":sum(x>0 for x in pnl)/len(pnl) if pnl else None,
        "profit_factor":gains/losses if losses else None,
        "sharpe_annualized_zero_rf":statistics.mean(returns)/sd*math.sqrt(252) if sd>0 else None,
        "realized_pnl_cents":sum(pnl),"closed_trades":len(pnl),
        "daily_return_count":len(returns)}

def replay(market,horizon,sessions,plan,quotes,*,initial=INITIAL,bps=25,actions=()):
    require(market in MARKETS and horizon in HORIZONS and positive_int(initial)
        and type(bps) is int and bps in BPS,"BOOK_SCOPE")
    require(isinstance(sessions,list) and 1<=len(sessions)<=3000
        and sessions==sorted(set(sessions)) and all(date.fromisoformat(d).isoformat()==d for d in sessions),"CALENDAR")
    require(isinstance(plan,list) and len(plan)<=10000,"PLAN_SIZE")
    by_day={}
    keys=[]
    for p in plan:
        require(set(p)=={"stock_id","signal_date","quantity"} and valid_id(p["stock_id"])
            and positive_int(p["quantity"]) and p["signal_date"] in sessions,"PLAN_ROW")
        i=sessions.index(p["signal_date"]);k=(i,p["stock_id"])
        require(i+horizon<len(sessions),"ENDPOINT_NOT_OBSERVED")
        keys.append(k);by_day.setdefault(i+1,[]).append(p)
    require(keys==sorted(set(keys)),"PLAN_ORDER_OR_DUPLICATE")
    action_set=set(actions)
    cash=initial;receivable=[];positions={};closed=[];events=[];curve=[]
    def quote(day,sid,field):
        row=quotes.get(day,{}).get(sid)
        require(row is not None and set(row)=={"open","close"}
            and all(positive_int(z) for z in row.values()),"MISSING_OR_INVALID_QUOTE")
        return row[field]
    for i,day in enumerate(sessions):
        for due,amount in receivable:
            if due==i:cash+=amount
        receivable=[(due,amount) for due,amount in receivable if due>i]
        require(not any((day,s) in action_set for s in positions),"ACTION_REVIEW")
        for p in by_day.get(i,[]):
            sid=p["stock_id"];qty=p["quantity"]
            require((day,sid) not in action_set,"ACTION_REVIEW")
            if sid in positions:
                events.append({"date":day,"stock_id":sid,"kind":"REJECT_OVERLAP"})
                continue
            cost=trade_cost(quote(day,sid,"open"),qty,bps,"BUY")
            if cost["cash_cents"]>cash:
                events.append({"date":day,"stock_id":sid,"kind":"REJECT_CASH"})
                continue
            cash-=cost["cash_cents"]
            positions[sid]={"quantity":qty,"entry":day,"exit_index":i+horizon-1,
                "cost_cents":cost["cash_cents"]}
            events.append({"date":day,"stock_id":sid,"kind":"SIM_BUY","quantity":qty,**cost})
        for sid,p in sorted(positions.items()):
            if p["exit_index"]==i:
                sale=trade_cost(quote(day,sid,"close"),p["quantity"],bps,"SELL")
                receivable.append((i+2,sale["cash_cents"]))
                closed.append({"stock_id":sid,"entry":p["entry"],"exit":day,
                    "quantity":p["quantity"],"entry_cost_cents":p["cost_cents"],
                    "exit_proceeds_cents":sale["cash_cents"],"pnl_cents":sale["cash_cents"]-p["cost_cents"]})
                events.append({"date":day,"stock_id":sid,"kind":"SIM_SELL","quantity":p["quantity"],**sale})
        positions={s:p for s,p in positions.items() if p["exit_index"]!=i}
        marks=sum(p["quantity"]*quote(day,s,"close") for s,p in positions.items())
        pending=sum(z for _,z in receivable)
        equity=cash+pending+marks
        unrealized=marks-sum(p["cost_cents"] for p in positions.values())
        realized=sum(r["pnl_cents"] for r in closed)
        require(cash>=0 and pending>=0 and equity==initial+realized+unrealized,"CASH_CONSERVATION")
        curve.append({"date":day,"available_cash_cents":cash,"unsettled_sale_cents":pending,
            "market_value_cents":marks,"equity_cents":equity,"realized_pnl_cents":realized,
            "unrealized_pnl_cents":unrealized,"positions":len(positions)})
    require(not positions,"OPEN_POSITIONS_AT_END")
    require(len(closed)+sum(r["kind"].startswith("REJECT_") for r in events)==len(plan),"PLAN_CONSERVATION")
    return {"market":market,"horizon":horizon,"bps":bps,"initial_cents":initial,
        "synthetic_only":True,"planned_paths":len(plan),"events":events,"closed":closed,
        "curve":curve,"metrics":metrics(initial,curve,closed)}

def fixture(market):
    # Fictional dates/quotes only, not an official trading calendar.
    sessions=[(date(2000,1,1)+timedelta(days=i)).isoformat() for i in range(24)]
    ids=("2001","2002","2003") if market=="twse" else ("3001","3002","3003")
    plan=[{"stock_id":s,"signal_date":sessions[0],"quantity":1000 if i<2 else 100000}
        for i,s in enumerate(ids)]
    quotes={d:{ids[0]:{"open":10000,"close":10000+100*i},
        ids[1]:{"open":8000,"close":8000-50*i},
        ids[2]:{"open":10000,"close":10000}} for i,d in enumerate(sessions)}
    return sessions,plan,quotes

def run():
    books=[]
    for m in MARKETS:
        for h in HORIZONS:
            for b in BPS:
                book=replay(m,h,*fixture(m),bps=b)
                require(book==replay(m,h,*fixture(m),bps=b),"NONDETERMINISTIC")
                books.append(book)
    return {"status":"V113G_SYNTHETIC_CASH_LEDGER_COMPLETE","parent_cycle_sha256":PARENT_SHA,
        "synthetic_only":True,"independent_market_horizon_books":4,"cost_scenario_books":len(books),
        "synthetic_closed_trades":sum(len(b["closed"]) for b in books),
        "synthetic_cash_rejections":sum(e["kind"]=="REJECT_CASH" for b in books for e in b["events"]),
        "synthetic_equity_rows":sum(len(b["curve"]) for b in books),
        "books":books,"books_sha256":digest(books),"cash_conservation_verified":True,
        "assumed_fee":"0.001425","assumed_sell_tax":"0.003","slippage_bps":list(BPS),
        "settlement_delay_sessions_assumed":2,"minimum_fee_verified":False,"tick_size_verified":False,
        "broker_settlement_verified":False,"official_calendar_verified":False,
        "real_cash_ledger_verified":False,"real_settled_paths":0,"actual_fills":0,
        "profitability_verified":False,"prospective_protocol_activated":False,
        "actual_predictions_issued":0,"http_requests":0,"model_fit_runs":0,
        "production_neon_writes":0,"line_messages_sent":0,"orders_submitted":0,
        "trade_authorized":False,"model_release":"BLOCKED"}

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--parent",type=Path,required=True)
    p.add_argument("--output",type=Path,required=True)
    a=p.parse_args()
    from scripts import v113f_dec04_encrypted_checkpoint as f
    parent=a.parent.absolute();out=a.output.absolute()
    require(parent.parent==out.parent and out.suffix==".json" and not out.exists()
        and not out.is_symlink() and not f.v.p._is_reparse(parent)
        and not any(f.v.p._is_reparse(q) or not q.is_dir() or (q/".git").exists()
            for q in (out.parent,*out.parent.parents)),"PRIVATE_SCOPE")
    r=f.v.c.b.a.pinned(parent,PARENT_SHA,1024*1024)
    require(r["status"]=="V113F2_SYNTHETIC_DAILY_CYCLE_PREFLIGHT_COMPLETE"
        and r["synthetic_only"] is True and r["actual_market_sessions_advanced"]==0
        and r["profitability_verified"] is False and r["model_release"]=="BLOCKED","PARENT_SCOPE")
    report=run()
    raw=canonical(report)
    require(len(raw)<=4*1024*1024,"OUTPUT_SIZE")
    with out.open("xb") as fobj:fobj.write(raw)
    print(json.dumps({**{k:v for k,v in report.items() if k!="books"},
        "primary_synthetic_metrics":[{"market":b["market"],"horizon":b["horizon"],**b["metrics"]}
            for b in report["books"] if b["bps"]==25],
        "report_sha256":hashlib.sha256(raw).hexdigest()},indent=2,allow_nan=False))
    print(out)

if __name__=="__main__":main()
