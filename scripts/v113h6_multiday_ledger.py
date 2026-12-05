"""V113H.6 append-only historical quote ledger over authenticated H5 sessions.

No HTTP, actual fills, new signals, reinvestment, scheduler or trade release.
Only the original 20 independent research windows. Replay from pinned baseline
on each invocation; completed endpoints are immutable even when later data exist.
"""
import argparse
from collections import Counter
from copy import deepcopy
from datetime import datetime,timezone
import json
from pathlib import Path
import shutil
from scripts import v113h5_dated_state_chain as h
from scripts import v113h2_ledger_continuation as l

g=l.g;c=l.c;v=l.v;d=l.d;a=l.a;b=l.b;require=l.require
o=h.o;f=h.f
PARENT_NAME="v113h5-dated-state-preflight-20261205-152924-782.json"
PARENT_SHA="b5ea598ffccfb00eca5fc64b8a44462ffd02c71b61d91e5fa36b4fc143cdee70"
WORK="v113h6-ledger-chain"

def append_window(w,old,sources,days):
    day=days[-1]
    require(old["rows_sha256"]==g.digest(old["rows"]) and old["selected_sha256"]==w["selected_sha256"],"PARENT_WINDOW_DIGEST")
    if old["endpoint_date_candidate"] is not None:
        require(old["endpoint_date_candidate"] in days[:-1],"ENDPOINT_SCOPE")
        return deepcopy(old)
    z=c.evaluate_window(w,days,sources)
    out=deepcopy(old)
    m=w["market"];entry=z["entry_date_candidate"];end=z["endpoint_date_candidate"]
    for row,e in zip(out["rows"],z["rows"],strict=True):
        sid=row["stock_id"];key=m,sid
        require((sid,row["rank"])==(e["stock_id"],e["rank"]),"PATH_IDENTITY")
        bar=b.p.quote(m,sid,sources[day])
        affected=key in sources[day]["affected"]
        if old["entry_date_candidate"] is None:
            require(entry==day and not row["marks"] and row["hypothetical_quantity"] is None,"ENTRY_SCOPE")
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
        row["marks"].append({"date":day,"market_value_cents":mark})
        row["core_status"]=e["status"]
        row["hypothetical_exit_proceeds_cents"]=None
        row["hypothetical_closed_pnl_cents"]=None
        row["quote_liquidation_status"]="PENDING_ENDPOINT"
        if end is not None:
            require(end==day,"ENDPOINT_SCOPE")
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
    out["quote_nav_curve"].append({"date":day,"hypothetical_cash_cents":cash,"quote_nav_cents":nav})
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


def step(reg,old,sources,day):
    require(day in h.c.schedule(),"DATE_SCOPE")
    dates=[*d.DATES,*h.c.schedule()[:h.c.schedule().index(day)+1]]
    require(day in sources and set(sources)==set(dates),"SOURCE_SCOPE")
    windows=[append_window(w,z,sources,dates) for w,z in zip(reg["windows"],old,strict=True)]
    require(len(windows)==len(old) and sum(w["path_count"] for w in windows)==sum(w["path_count"] for w in old),
        "WINDOW_CONSERVATION")
    require(all(w["settled"] is False and w["net_return"] is None and w["actual_fills"]==0 for w in windows),"RELEASE_SCOPE")
    return windows

def endpoint_plan(reg):
    days=[*d.DATES,*h.c.schedule()]
    return [{"market":w["market"],"signal_date":w["signal_date"],"horizon":w["horizon"],
        "path_count":w["selection_count"],"candidate_endpoint":days[i] if i<len(days) else None}
        for w in reg["windows"] for i in [days.index(w["signal_date"])+w["horizon"]]]

def preflight(root):
    paths,base,plans=h.preflight(root)
    prior=v.c.b.a.pinned(root/PARENT_NAME,PARENT_SHA,1024*1024)
    require(prior["status"]=="V113H5_CALENDAR_INTAKE_PREFLIGHT_COMPLETE"
        and prior["plans"]==plans and prior["plans_sha256"]==v.a.digest(plans)
        and prior["historical_intake_exact_replay"] is True
        and prior["real_next_session_advanced"] is False and prior["model_release"]=="BLOCKED","PARENT_SCOPE")
    _,_,reg,sources,windows=o.preflight(root)
    ep=endpoint_plan(reg)
    require(len(ep)==20 and sum(z["path_count"] for z in ep)==2856
        and sum(z["candidate_endpoint"] is not None for z in ep)==16,"ENDPOINT_PLAN")
    return paths,base,reg,sources,windows,ep

def report(day,windows,state_pin,source_pin,parent):
    require(len(windows)==20 and sum(w["path_count"] for w in windows)==2856,"BASELINE_SCOPE")
    return {"kind":"V113H6_HISTORICAL_LEDGER_SCENARIOS_ONLY","date":day,
        "parent_ledger_sha256":parent,"state_marker_sha256":state_pin,"source_capture_sha256":source_pin,
        "windows":windows,"windows_sha256":g.digest(windows),
        "research_windows":20,"selected_paths":2856,
        "endpoint_observed_windows":sum(w["endpoint_date_candidate"] is not None for w in windows),
        "quote_liquidation_complete_windows":sum(w.get("quote_liquidation_complete",False) for w in windows),
        "actual_fills":0,"settled_paths":0,"real_cash_ledger_verified":False,
        "profitability_verified":False,"trade_authorized":False,"model_release":"BLOCKED"}

def run(root,paths,reg,sources,windows,secret,models,day,now):
    require(day in h.c.schedule(),"DATE_SCOPE")
    idx=h.c.schedule().index(day)
    h.intake.gate(day,now())
    require(shutil.disk_usage(root).free>o.MIN_FREE,"FREE_SPACE")
    # Shared H5 lock: no concurrent mutation of source/state while replaying.
    with h.lock(root):
        chain=root/h.WORK
        dates=h.workspace_days(chain)
        require(len(dates)>=idx+1,"STATE_NOT_READY")
        work=root/WORK
        if not work.exists():work.mkdir(exist_ok=False)
        o.safe_dir(work)
        names=sorted(q.name for q in work.iterdir())
        require(names==[z+".json" for z in h.c.schedule()[:len(names)]]
            and len(names) in (idx,idx+1),"LEDGER_DATE_GAP")
        for name in names:
            q=work/name
            require(q.is_file() and not v.p._is_reparse(q),"LEDGER_FILE_SCOPE")
        state=h.x.load_checkpoint(paths["checkpoint"],secret)
        state_parent=h.x.MARKER_SHA
        ledger_parent=h.r.h.PARENT_SHA
        for j,session in enumerate(dates[:idx+1]):
            pin,cap,source,(nxt,groups,scores)=h.reopen(chain/session,secret,state_parent,session,now())
            require(nxt[0]==state[0]+[session] and scores==h.score(groups,models,session,state[0][-1]),"STATE_CHAIN_REPLAY")
            state=nxt;state_parent=pin
            sources={**sources,session:source}
            previous=windows
            windows=step(reg,previous,sources,session)
            if j==0:require(windows==l.advance(reg,previous,
                {k:sources[k] for k in d.DATES},source),"H2_FIRST_DAY_PARITY")
            expected=report(session,windows,pin,cap,ledger_parent)
            target=work/(session+".json")
            if j<idx:require(target.is_file(),"LEDGER_PRIOR_MISSING")
            ledger_parent=o.file_stage(target,expected)
        return {k:z for k,z in expected.items() if k!="windows"},ledger_parent

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--root",type=Path,required=True)
    p.add_argument("--output",type=Path)
    p.add_argument("--day")
    p.add_argument("--vault",type=Path)
    z=p.parse_args();root=z.root.absolute()
    require(bool(z.day)==bool(z.vault) and bool(z.output)!=bool(z.day),"MODE")
    now=lambda:datetime.now(timezone.utc)
    if z.day:h.intake.gate(z.day,now())
    paths,base,reg,sources,windows,ep=preflight(root)
    common={**base,"parent_sha256":PARENT_SHA,"research_windows":20,"selected_paths":2856,
        "scheduled_sessions":18,"planned_endpoint_windows":16,"beyond_calendar_windows":4,
        "baseline_exact_replay":True,"separate_window_scenarios":True,"overlapping_windows_not_aggregated":True,
        "sale_proceeds_not_reinvested":True,"completed_endpoints_immutable":True,
        "new_signal_windows_added":0,"fixed_ledger_workspace":WORK,
        "actual_session_calendar_verified":False,"corporate_action_coverage_verified":False,
        "real_cash_ledger_verified":False,"execution_verified":False,
        "actual_fills":0,"settled_paths":0,"live_scheduler_enabled":False,
        "prospective_protocol_activated":False,"profitability_verified":False,
        **{k:0 for k in d.ZERO},"trade_authorized":False,"model_release":"BLOCKED"}
    if z.day:
        _,models=v.load(paths["artifact"])
        from scripts.twse_archive_key_vault import load_archive_key_hex
        key=load_archive_key_hex(z.vault)
        try:secret=h.seed.secret_from_key(key)
        finally:del key
        try:result,pin=run(root,paths,reg,sources,windows,secret,models,z.day,now)
        finally:del secret
        result={**common,**result,"status":"V113H6_DATED_LEDGER_SCENARIOS_COMPLETE",
            "ledger_advanced":True,"real_vaults_opened":1,"report_sha256":pin}
    else:
        out=z.output.absolute()
        require(out.parent==root and out.suffix==".json" and not out.exists() and not out.is_symlink(),"OUTPUT_SCOPE")
        result={**common,"status":"V113H6_MULTIDAY_LEDGER_PREFLIGHT_COMPLETE",
            "endpoint_plan":ep,"endpoint_plan_sha256":g.digest(ep),
            "endpoint_observed_windows":0,"quote_liquidation_complete_windows":0,
            "ledger_advanced":False,"real_vaults_opened":0}
        o.write(out,result)
        result={**result,"report_sha256":f.file_sha(out)}
        print(out)
    print(json.dumps(result,indent=2,allow_nan=False))

if __name__=="__main__":main()
