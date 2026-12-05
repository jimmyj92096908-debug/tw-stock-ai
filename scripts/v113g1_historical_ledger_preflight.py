"""V113G.1: pinned historical quote-to-capital bridge, not execution.

Each window is a separate equal-budget scenario; never sum overlapping windows.
Sizing uses only entry-day quotes and events. Later gaps/actions invalidate NAV
from their first observation, without retroactively deleting entry candidates.
No exit yet, no real fills, no primary-arm promotion, no new market requests.
"""
import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
from scripts import v113g_synthetic_cash_ledger as g
from scripts import v113e3_preentry_commitment as t

c=t.c;p=c.p;v=c.v;a=c.a;d=c.d;require=c.require
LEDGER_SHA="c5d26ebdd75c6caba9332ad4edfe7bb0bf55df745dd5f9455a593b80d016cb44"
COMMIT_SHA="b95ce693842170684aedca98bb798615521ba359a56819591b72d6c3a85e7eb8"

def cents(units):
    require(type(units) is int and units>0,"QUOTE_UNITS")
    # Existing quote units are 1/10000 NTD; reject fractional cents.
    return units//100 if units%100==0 else None

def size(price,budget,bps):
    require(g.positive_int(price) and type(budget) is int and budget>=0
        and type(bps) is int and bps in g.BPS,"SIZE_INPUT")
    hi=budget//price;lo=0
    while lo<hi:
        mid=(lo+hi+1)//2
        if g.trade_cost(price,mid,bps,"BUY")["cash_cents"]<=budget:lo=mid
        else:hi=mid-1
    paid=g.trade_cost(price,lo,bps,"BUY")["cash_cents"] if lo else 0
    require(paid<=budget,"BUDGET")
    return lo,paid

def window_candidate(w,z,sources,*,initial=g.INITIAL,bps=25):
    require(g.positive_int(initial) and type(bps) is int and bps in g.BPS,"CAPITAL_SCOPE")
    require(z==c.evaluate_window(w,d.DATES,sources),"CORE_WINDOW_REPLAY")
    require(z["endpoint_date_candidate"] is None and not z["scenario_complete"],"UNEXPECTED_ENDPOINT")
    days=d.DATES[d.DATES.index(w["signal_date"])+1:]
    m=w["market"];entry=w["entry_date_candidate"];n=w["selection_count"]
    budget=initial//n
    rows=[]
    for prior in z["rows"]:
        sid=prior["stock_id"];key=m,sid
        qty=paid=None
        marks=[]
        status="ENTRY_SESSION_NOT_OBSERVED"
        if entry is not None:
            bar=p.quote(m,sid,sources[entry])
            if key in sources[entry]["affected"]:status="ENTRY_ACTION_REVIEW"
            elif bar is None:status="ENTRY_QUOTE_REVIEW"
            else:
                price=cents(bar["open_price_units"])
                if price is None:status="ENTRY_CENT_PRECISION_REVIEW"
                else:
                    qty,paid=size(price,budget,bps)
                    status="SIZED_QUOTE_CANDIDATE" if qty else "ZERO_SHARE_BUDGET"
        blocked=qty is None
        for day in days:
            bar=p.quote(m,sid,sources[day])
            if key in sources[day]["affected"] or bar is None:blocked=True
            close=cents(bar["close_price_units"]) if bar is not None else None
            if close is None:blocked=True
            marks.append({"date":day,"market_value_cents":None if blocked else qty*close})
        rows.append({"stock_id":sid,"rank":prior["rank"],"core_status":prior["status"],
            "entry_candidate_status":status,"entry_open_units":prior["entry_open_units"],
            "budget_cents":budget,"hypothetical_quantity":qty,"hypothetical_cost_cents":paid,
            "marks":marks,"actual_fill_verified":False,"settled":False,"realized_pnl_cents":None})
    known=all(r["hypothetical_cost_cents"] is not None for r in rows)
    cash=initial-sum(r["hypothetical_cost_cents"] for r in rows) if known else None
    require(cash is None or cash>=0,"WINDOW_CASH_CONSERVATION")
    curve=[]
    for i,day in enumerate(days):
        values=[r["marks"][i]["market_value_cents"] for r in rows]
        nav=cash+sum(values) if cash is not None and all(x is not None for x in values) else None
        curve.append({"date":day,"hypothetical_cash_cents":cash,"quote_nav_cents":nav})
    return {"market":m,"signal_date":w["signal_date"],"horizon":w["horizon"],
        "primary_stride_arm":w["primary_stride_arm"],"selected_sha256":w["selected_sha256"],
        "entry_date_candidate":entry,"endpoint_date_candidate":None,
        "path_count":n,"initial_cents":initial,"bps":bps,"budget_per_path_cents":budget,
        "counts":dict(Counter(r["entry_candidate_status"] for r in rows)),
        "core_counts":z["counts"],"candidate_cash_cents":cash,"quote_nav_curve":curve,
        "rows":rows,"rows_sha256":g.digest(rows),"settled":False,"net_return":None,
        "actual_fills":0}

def build(reg,core,commit,sources):
    latest=t.latest_windows(reg)
    require(commit["selected_windows"]==latest and commit["selected_paths"]==566
        and commit["primary_stride_windows"]==0
        and commit["selected_windows_sha256"]==v.a.digest(latest)
        and commit["settlement_core_sha256"]==t.CORE_SHA
        and commit["signal_generation_kind"]=="HISTORICAL_RECONSTRUCTION"
        and commit["prospective_protocol_activated"] is False,"COMMITMENT_SCOPE")
    require(core["status"]=="V113E2_FIXED_HORIZON_CORE_PENDING_AUDIT_COMPLETE"
        and core["exact_evidence_replay"] is True and core["windows_sha256"]==v.a.digest(core["windows"])
        and core["settled_paths"]==0 and core["model_release"]=="BLOCKED"
        and core["counts"]=={"PENDING_ENDPOINT":2283,"ENTRY_SESSION_NOT_OBSERVED":566,
            "OBSERVED_ACTION_REVIEW":5,"OBSERVED_QUOTE_GAP_REVIEW":2},"CORE_SCOPE")
    windows=[window_candidate(w,z,sources) for w,z in zip(reg["windows"],core["windows"],strict=True)]
    counts=Counter();original=Counter()
    for w in windows:counts.update(w["counts"]);original.update(w["core_counts"])
    require(len(windows)==20 and sum(counts.values())==2856 and dict(original)==core["counts"]
        and counts["ENTRY_SESSION_NOT_OBSERVED"]==566
        and sum(w["path_count"] for w in windows if w["primary_stride_arm"])==576
        and sum(w["primary_stride_arm"] for w in windows)==4,"PATH_CONSERVATION")
    return {"status":"V113G1_HISTORICAL_LEDGER_PREFLIGHT_COMPLETE",
        "synthetic_ledger_sha256":LEDGER_SHA,"registry_sha256":p.REGISTRY_SHA,
        "core_sha256":t.CORE_SHA,"commitment_sha256":COMMIT_SHA,"source_sha256":a.WEEK_SHA,
        "observation_cutoff":t.e.ASOF,"research_windows":20,"selected_paths":2856,
        "primary_windows":4,"primary_paths":576,"latest_commitment_paths":566,
        "counts":dict(counts),"core_counts":dict(original),
        "windows":windows,"windows_sha256":g.digest(windows),
        "initial_cents_per_independent_window":g.INITIAL,"bps_assumed":25,
        "separate_window_scenarios":True,"overlapping_windows_not_aggregated":True,
        "entry_sizing_only_uses_entry_day":True,"unresolved_marks_never_imputed":True,
        "historical_replay_only":True,"official_calendar_verified":False,
        "corporate_action_coverage_verified":False,"execution_verified":False,
        "real_cash_ledger_verified":False,"settled_paths":0,"actual_fills":0,
        "prospective_protocol_activated":False,"profitability_verified":False,
        **{k:0 for k in d.ZERO},"trade_authorized":False,"model_release":"BLOCKED"}

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    for name in ("root","ledger","registry","core","commitment","sources","output"):
        parser.add_argument("--"+name,type=Path,required=True)
    x=parser.parse_args();root=x.root.absolute();out=x.output.absolute()
    inputs=[q.absolute() for q in (x.ledger,x.registry,x.core,x.commitment)]
    folder=x.sources.absolute()
    require(all(q.parent==root for q in inputs+[out,folder])
        and not any(v.p._is_reparse(q) or not q.is_dir() or (q/".git").exists()
            for q in (root,*root.parents,folder))
        and not any(v.p._is_reparse(q) for q in inputs)
        and out.suffix==".json" and not out.exists() and not out.is_symlink(),"PRIVATE_SCOPE")
    ledger,reg,core,commit=[v.c.b.a.pinned(q,pin,8*1024*1024)
        for q,pin in zip(inputs,(LEDGER_SHA,p.REGISTRY_SHA,t.CORE_SHA,COMMIT_SHA),strict=True)]
    require(ledger["status"]=="V113G_SYNTHETIC_CASH_LEDGER_COMPLETE"
        and ledger["synthetic_only"] is True and ledger["cash_conservation_verified"] is True
        and ledger["books_sha256"]==g.digest(ledger["books"])
        and ledger["real_cash_ledger_verified"] is False,"LEDGER_PARENT")
    report=build(reg,core,commit,a.load_week(folder))
    raw=g.canonical(report);require(len(raw)<=16*1024*1024,"OUTPUT_SIZE")
    a.e.t.write_once(out,raw)
    print(json.dumps({**{k:z for k,z in report.items() if k!="windows"},
        "window_summaries":[{k:z for k,z in w.items() if k!="rows"} for w in report["windows"]],
        "report_sha256":hashlib.sha256(raw).hexdigest()},indent=2,allow_nan=False))
    print(out)

if __name__=="__main__":main()
