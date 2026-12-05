"""V113H.2: append one observed candidate session to pinned research ledgers.

Independent window scenarios, no actual fills, no reinvestment, no prospective
certification. Missing marks/actions stay unknown; old sizing and marks immutable.
Default CLI replays the pinned baseline; explicit capture advances Dec 7 only.
"""
import argparse
from collections import Counter
from copy import deepcopy
from datetime import datetime,timezone
import json
from pathlib import Path
from scripts import v113h1_single_session_runner as r
from scripts import v113g1_historical_ledger_preflight as b

g=b.g;c=b.c;v=b.v;d=b.d;a=b.a;require=b.require
PARENT_SHA="9448b853e0b209d00be55b954ed2de164bdac07214141a92049b74d3857694dd"
DAY=r.DAY

def baseline(reg,ledger,sources):
    require(ledger["status"]=="V113G1_HISTORICAL_LEDGER_PREFLIGHT_COMPLETE"
        and ledger["windows_sha256"]==g.digest(ledger["windows"])
        and ledger["selected_paths"]==2856 and ledger["settled_paths"]==0
        and ledger["model_release"]=="BLOCKED","LEDGER_SCOPE")
    expected=[b.window_candidate(w,c.evaluate_window(w,d.DATES,sources),sources)
        for w in reg["windows"]]
    require(expected==ledger["windows"] and len(expected)==20
        and sum(w["path_count"] for w in expected)==2856,"LEDGER_REPLAY_DRIFT")
    return expected

def append_window(w,old,sources):
    prior={k:sources[k] for k in d.DATES}
    require(old==b.window_candidate(w,c.evaluate_window(w,d.DATES,prior),prior),"PARENT_WINDOW_DRIFT")
    days=[*d.DATES,DAY]
    z=c.evaluate_window(w,days,sources)
    out=deepcopy(old)
    m=w["market"];entry=z["entry_date_candidate"];end=z["endpoint_date_candidate"]
    for row,e in zip(out["rows"],z["rows"],strict=True):
        sid=row["stock_id"];key=m,sid
        require((sid,row["rank"])==(e["stock_id"],e["rank"]),"PATH_IDENTITY")
        bar=b.p.quote(m,sid,sources[DAY])
        affected=key in sources[DAY]["affected"]
        if old["entry_date_candidate"] is None:
            require(entry==DAY and not row["marks"] and row["hypothetical_quantity"] is None,"ENTRY_SCOPE")
            row["entry_open_units"]=e["entry_open_units"]
            if affected:status="ENTRY_ACTION_REVIEW"
            elif bar is None:status="ENTRY_QUOTE_REVIEW"
            else:
                price=b.cents(bar["open_price_units"])
                if price is None:status="ENTRY_CENT_PRECISION_REVIEW"
                else:
                    qty,paid=b.size(price,row["budget_cents"],old["bps"])
                    row["hypothetical_quantity"]=qty;row["hypothetical_cost_cents"]=paid
                    status="SIZED_QUOTE_CANDIDATE" if qty else "ZERO_SHARE_BUDGET"
            row["entry_candidate_status"]=status
        qty=row["hypothetical_quantity"]
        close=b.cents(bar["close_price_units"]) if bar is not None else None
        blocked=(qty is None or affected or close is None
            or any(x["market_value_cents"] is None for x in row["marks"]))
        mark=None if blocked else qty*close
        row["marks"].append({"date":DAY,"market_value_cents":mark})
        row["core_status"]=e["status"]
        row["hypothetical_exit_proceeds_cents"]=None
        row["hypothetical_closed_pnl_cents"]=None
        row["quote_liquidation_status"]="PENDING_ENDPOINT"
        if end is not None:
            require(end==DAY,"ENDPOINT_SCOPE")
            row["quote_liquidation_status"]="ENDPOINT_REVIEW"
            if not blocked and e["status"]=="QUOTE_SCENARIO_COMPLETE":
                proceeds=g.trade_cost(close,qty,old["bps"],"SELL")["cash_cents"] if qty else 0
                row["hypothetical_exit_proceeds_cents"]=proceeds
                row["hypothetical_closed_pnl_cents"]=proceeds-row["hypothetical_cost_cents"]
                row["quote_liquidation_status"]="QUOTE_LIQUIDATION_CANDIDATE" if qty else "ZERO_SHARE_NO_TRADE"
    rows=out["rows"]
    paid=[z["hypothetical_cost_cents"] for z in rows]
    cash=old["initial_cents"]-sum(paid) if all(x is not None for x in paid) else None
    require(cash is None or cash>=0,"CASH_CONSERVATION")
    if old["entry_date_candidate"] is not None:
        require(cash==old["candidate_cash_cents"]
            and all(all(x[k]==y[k] for k in ("entry_candidate_status","entry_open_units",
                "hypothetical_quantity","hypothetical_cost_cents"))
                and x["marks"][:-1]==y["marks"] for x,y in zip(rows,old["rows"],strict=True)),
            "HISTORICAL_ENTRY_DRIFT")
    marks=[z["marks"][-1]["market_value_cents"] for z in rows]
    nav=cash+sum(marks) if cash is not None and all(x is not None for x in marks) else None
    out["quote_nav_curve"].append({"date":DAY,"hypothetical_cash_cents":cash,"quote_nav_cents":nav})
    proceeds=[z["hypothetical_exit_proceeds_cents"] for z in rows]
    final=cash+sum(proceeds) if end is not None and cash is not None and all(x is not None for x in proceeds) else None
    if final is not None:
        require(final==old["initial_cents"]+sum(z["hypothetical_closed_pnl_cents"] for z in rows),
            "LIQUIDATION_CONSERVATION")
    out.update(entry_date_candidate=entry,endpoint_date_candidate=end,
        candidate_cash_cents=cash,counts=dict(Counter(z["entry_candidate_status"] for z in rows)),
        core_counts=z["counts"],rows_sha256=g.digest(rows),
        quote_liquidation_counts=dict(Counter(z["quote_liquidation_status"] for z in rows)),
        hypothetical_final_equity_cents=final,
        hypothetical_net_return=final/old["initial_cents"]-1 if final is not None else None,
        hypothetical_unsettled_sale_proceeds_cents=sum(proceeds) if final is not None else None,
        quote_liquidation_complete=final is not None)
    return out

def advance(reg,old,sources,new):
    require(set(sources)==set(d.DATES) and DAY not in sources,"SOURCE_SCOPE")
    extended={**sources,DAY:new}
    windows=[append_window(w,z,extended) for w,z in zip(reg["windows"],old,strict=True)]
    require(len(windows)==20 and sum(w["path_count"] for w in windows)==2856
        and sum(w["endpoint_date_candidate"]==DAY for w in windows)==2
        and sum(w["path_count"] for w in windows if w["endpoint_date_candidate"]==DAY)==288,
        "WINDOW_CONSERVATION")
    return windows

def main():
    p=argparse.ArgumentParser(description=__doc__)
    for n in ("root","parent","ledger","registry","sources","output"):
        p.add_argument("--"+n,type=Path,required=True)
    p.add_argument("--daily-capture",type=Path);p.add_argument("--capture-sha")
    x=p.parse_args();root=x.root.absolute();out=x.output.absolute()
    inputs=[getattr(x,n).absolute() for n in ("parent","ledger","registry")]
    folder=x.sources.absolute();cap=x.daily_capture.absolute() if x.daily_capture else None
    require(all(q.parent==root for q in inputs+[folder,out]+([cap] if cap else []))
        and not any(v.p._is_reparse(q) or not q.is_dir() or (q/".git").exists()
            for q in (root,*root.parents,folder,*([cap] if cap else [])))
        and not any(v.p._is_reparse(q) for q in inputs)
        and out.suffix==".json" and not out.exists() and not out.is_symlink()
        and bool(cap)==bool(x.capture_sha),"PRIVATE_SCOPE")
    parent,ledger,reg=[v.c.b.a.pinned(q,pin,16*1024*1024) for q,pin in zip(
        inputs,(PARENT_SHA,r.h.PARENT_SHA,b.p.REGISTRY_SHA),strict=True)]
    require(parent["status"]=="V113H1_SINGLE_SESSION_PREFLIGHT_COMPLETE"
        and parent["candidate_date"]==DAY and parent["historical_inference_exact_replay"] is True
        and parent["real_next_session_advanced"] is False and parent["model_release"]=="BLOCKED",
        "RUNNER_PARENT")
    sources=a.load_week(folder);old=baseline(reg,ledger,sources)
    result={"status":"V113H2_LEDGER_CONTINUATION_PREFLIGHT_COMPLETE",
        "parent_runner_sha256":PARENT_SHA,"parent_ledger_sha256":r.h.PARENT_SHA,
        "registry_sha256":b.p.REGISTRY_SHA,"candidate_date":DAY,"baseline_exact_replay":True,
        "research_windows":20,"selected_paths":2856,"baseline_pending_entries":566,
        "candidate_endpoint_windows_if_next_session_observed":2,
        "candidate_endpoint_paths_if_next_session_observed":288,
        "real_next_session_advanced":False,"quote_liquidation_complete_windows":0,
        "actual_fills":0,"settled_paths":0,"overlapping_windows_not_aggregated":True,
        "sale_proceeds_not_reinvested":True,"official_calendar_verified":False,
        "corporate_action_coverage_verified":False,"execution_verified":False,
        "real_cash_ledger_verified":False,"prospective_protocol_activated":False,
        "profitability_verified":False,"live_scheduler_enabled":False,
        **{k:0 for k in d.ZERO},"trade_authorized":False,"model_release":"BLOCKED"}
    if cap:
        new=r.load_capture(cap,x.capture_sha,datetime.now(timezone.utc))
        windows=advance(reg,old,sources,new)
        require(r.load_capture(cap,x.capture_sha,datetime.now(timezone.utc))==new,"CAPTURE_DRIFT")
        result.update(status="V113H2_DATED_LEDGER_SCENARIOS_COMPLETE",
            source_capture_sha256=x.capture_sha,real_next_session_advanced=True,
            windows=windows,windows_sha256=g.digest(windows),
            quote_liquidation_complete_windows=sum(w["quote_liquidation_complete"] for w in windows))
    raw=g.canonical(result);require(len(raw)<=16*1024*1024,"OUTPUT_SIZE")
    a.e.t.write_once(out,raw)
    print(json.dumps({**{k:z for k,z in result.items() if k!="windows"},
        "report_sha256":r.f.file_sha(out)},indent=2,allow_nan=False))
    print(out)

if __name__=="__main__":main()
