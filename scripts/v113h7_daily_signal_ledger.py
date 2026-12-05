"""V113H.7 daily signal registration and independent quote-ledger tracking.

Uses authenticated H5 state and exact H6 historical ledger replay. New windows
are diagnostics only, never prospective-certified. No new HTTP or actual fills.
"""
import argparse
from collections import Counter
from copy import deepcopy
from datetime import datetime,timezone
import json
import math
from pathlib import Path
import shutil
from scripts import v113h6_multiday_ledger as l

h=l.h;g=l.g;b=l.b;v=l.v;d=l.d;o=l.o;f=l.f;require=l.require
PARENT_NAME="v113h6-multiday-ledger-20261205-154122-478.json"
PARENT_SHA="413137b92ee805df231e5233cb2c9cd31b9122d3b1cdf093089271d7f9cea803"
WORK="v113h7-signal-ledger-chain"
MAX_REPORT=32*1024*1024

def select(groups,scores,day):
    require(day in h.c.schedule() and [z["market"] for z in groups]==list(h.x.a.MARKETS)
        and [z["market"] for z in scores]==list(h.x.a.MARKETS),"SIGNAL_SCOPE")
    out=[]
    for group,s in zip(groups,scores,strict=True):
        n=s["cohort_rows"]
        require(s["date"]==group["date"]==day and s["chip_source_date"]==group["chip_source_date"]
            and group["feature_sha256"]==v.a.digest(group["rows"])
            and n==group["joined_feature_rows"]==len(group["rows"])>=10,"SIGNAL_FEATURE_SCOPE")
        ids={r["stock_id"] for r in group["rows"]}
        require(len(ids)==n and set(s["scores"])=={"5","20"},"SIGNAL_ROSTER")
        for horizon in (5,20):
            rows=s["scores"][str(horizon)];top=math.ceil(n*.2)
            require(len(rows)==n and {r["stock_id"] for r in rows}==ids
                and all(set(r)=={"stock_id","rank","score","research_top20"}
                    and type(r["stock_id"]) is str and len(r["stock_id"])==4
                    and r["stock_id"].isascii() and r["stock_id"].isdigit()
                    and r["stock_id"] not in ("1589","1808")
                    and type(r["score"]) in (float,int) and math.isfinite(r["score"])
                    and type(r["rank"]) is int and r["rank"]==i+1
                    and r["research_top20"] is (i<top) for i,r in enumerate(rows))
                and rows==sorted(rows,key=lambda r:(-r["score"],r["stock_id"])),"SIGNAL_RANK")
            selected=[{k:r[k] for k in ("stock_id","rank","score")} for r in rows[:top]]
            out.append({"market":s["market"],"signal_date":day,"horizon":horizon,
                "cohort_rows":n,"source_feature_sha256":group["feature_sha256"],
                "score_rows_sha256":v.a.digest(rows),"selected":selected,
                "selected_sha256":v.a.digest(selected),"selection_count":top,
                "primary_stride_arm":False,"entry_session_offset":1,"endpoint_session_offset":horizon,
                "entry_date_candidate":None,"endpoint_date_candidate":None,
                "settled":False,"net_return":None,"missing_outcome_policy":"WINDOW_NET_UNKNOWN_NO_IMPUTATION",
                "signal_kind":"DATED_RESEARCH_DIAGNOSTIC_ONLY"})
    require(len(out)==4,"SIGNAL_COUNT")
    return out

def empty(w):
    n=w["selection_count"];initial=g.INITIAL;budget=initial//n
    rows=[{"stock_id":z["stock_id"],"rank":z["rank"],"core_status":"ENTRY_SESSION_NOT_OBSERVED",
        "entry_candidate_status":"ENTRY_SESSION_NOT_OBSERVED","entry_open_units":None,
        "budget_cents":budget,"hypothetical_quantity":None,"hypothetical_cost_cents":None,
        "marks":[],"actual_fill_verified":False,"settled":False,"realized_pnl_cents":None}
        for z in w["selected"]]
    return {**{k:w[k] for k in ("market","signal_date","horizon","primary_stride_arm","selected_sha256")},
        "entry_date_candidate":None,"endpoint_date_candidate":None,"path_count":n,
        "initial_cents":initial,"bps":25,"budget_per_path_cents":budget,
        "counts":{"ENTRY_SESSION_NOT_OBSERVED":n},"core_counts":{"ENTRY_SESSION_NOT_OBSERVED":n},
        "candidate_cash_cents":None,"quote_nav_curve":[],"rows":rows,"rows_sha256":g.digest(rows),
        "settled":False,"net_return":None,"actual_fills":0}

def evaluate(w,days,sources):
    require(w["signal_kind"]=="DATED_RESEARCH_DIAGNOSTIC_ONLY"
        and w["signal_date"] in days and w["horizon"] in (5,20)
        and w["entry_date_candidate"] is None and w["endpoint_date_candidate"] is None
        and w["selected_sha256"]==v.a.digest(w["selected"])
        and w["settled"] is False and w["net_return"] is None
        and w["entry_session_offset"]==1 and w["endpoint_session_offset"]==w["horizon"],"WINDOW_SCOPE")
    i=days.index(w["signal_date"]);horizon=w["horizon"];m=w["market"]
    observed=days[i+1:i+horizon+1]
    entry=observed[0] if observed else None
    endpoint=observed[-1] if len(observed)==horizon else None
    rows=[]
    for z in w["selected"]:
        sid=z["stock_id"];key=m,sid
        bars=[b.p.quote(m,sid,sources[day]) for day in observed]
        action=any(key in sources[day]["affected"] for day in observed)
        status=("OBSERVED_ACTION_REVIEW" if action else
            "OBSERVED_QUOTE_GAP_REVIEW" if any(bar is None for bar in bars) else
            "ENTRY_SESSION_NOT_OBSERVED" if entry is None else
            "PENDING_ENDPOINT" if endpoint is None else "QUOTE_SCENARIO_COMPLETE")
        rows.append({"stock_id":sid,"rank":z["rank"],"status":status,
            "entry_open_units":bars[0]["open_price_units"] if bars and bars[0] else None})
    return {"entry_date_candidate":entry,"endpoint_date_candidate":endpoint,
        "rows":rows,"counts":dict(Counter(z["status"] for z in rows))}

def append_window(w,old,sources,days):
    day=days[-1]
    require(old["rows_sha256"]==g.digest(old["rows"]) and old["selected_sha256"]==w["selected_sha256"],"PARENT_WINDOW_DIGEST")
    if old["endpoint_date_candidate"] is not None:
        require(old["endpoint_date_candidate"] in days[:-1],"ENDPOINT_SCOPE")
        return deepcopy(old)
    z=evaluate(w,days,sources)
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



def step(windows,books,groups,scores,sources,day):
    require(day in h.c.schedule(),"DATE_SCOPE")
    days=h.c.schedule()[:h.c.schedule().index(day)+1]
    require(set(sources)==set(days) and len(windows)==len(books)==4*(len(days)-1)
        and [w["signal_date"] for w in windows]==[x for x in days[:-1] for _ in range(4)],"DAILY_SCOPE")
    new=select(groups,scores,day)
    advanced=[append_window(w,z,sources,days) for w,z in zip(windows,books,strict=True)]
    return windows+new,advanced+[empty(w) for w in new]

def preflight(root):
    paths,base,reg,sources,books,ep=l.preflight(root)
    prior=v.c.b.a.pinned(root/PARENT_NAME,PARENT_SHA,1024*1024)
    require(prior["status"]=="V113H6_MULTIDAY_LEDGER_PREFLIGHT_COMPLETE"
        and prior["endpoint_plan"]==ep and prior["endpoint_plan_sha256"]==g.digest(ep)
        and prior["baseline_exact_replay"] is True and prior["ledger_advanced"] is False
        and prior["model_release"]=="BLOCKED","PARENT_SCOPE")
    return paths,base,reg,sources,books

def persist(path,obj):
    raw=g.canonical(obj)
    require(len(raw)<=MAX_REPORT,"REPORT_SCOPE")
    o.safe_dir(path.parent)
    # lstat raises for a not-yet-created output. Only absence is permitted;
    # permission errors, symlinks (including dangling ones), and junctions
    # must not be treated as a new output.
    try:
        path.lstat()
    except FileNotFoundError:
        l.a.e.t.write_once(path,raw)
    require(not v.p._is_reparse(path) and path.is_file(),"REPORT_SCOPE")
    require(o.read(path,MAX_REPORT)==obj,"SIGNAL_LEDGER_DRIFT")
    return f.file_sha(path)

def run(root,paths,reg,history,old,secret,models,day,now):
    h.intake.gate(day,now());idx=h.c.schedule().index(day)
    require(shutil.disk_usage(root).free>o.MIN_FREE,"FREE_SPACE")
    with h.lock(root):
        chain=root/h.WORK;dates=h.workspace_days(chain)
        require(len(dates)>=idx+1,"STATE_NOT_READY")
        historic=root/l.WORK;o.safe_dir(historic)
        work=root/WORK
        if not work.exists():work.mkdir(exist_ok=False)
        o.safe_dir(work)
        names=sorted(q.name for q in work.iterdir())
        require(names==[z+".json" for z in h.c.schedule()[:len(names)]]
            and len(names) in (idx,idx+1),"SIGNAL_CHAIN_GAP")
        state=h.x.load_checkpoint(paths["checkpoint"],secret);state_parent=h.x.MARKER_SHA
        ledger_parent=h.r.h.PARENT_SHA;parent=PARENT_SHA
        windows=[];books=[];sources={}
        for j,session in enumerate(dates[:idx+1]):
            pin,cap,source,(nxt,groups,scores)=h.reopen(chain/session,secret,state_parent,session,now())
            require(nxt[0]==state[0]+[session] and scores==h.score(groups,models,session,state[0][-1]),"STATE_CHAIN_REPLAY")
            state=nxt;state_parent=pin
            history={**history,session:source};old=l.step(reg,old,history,session)
            expected=l.report(session,old,pin,cap,ledger_parent)
            hp=historic/(session+".json")
            require(o.read(hp)==expected,"HISTORICAL_LEDGER_DRIFT")
            ledger_parent=f.file_sha(hp)
            sources={**sources,session:source}
            windows,books=step(windows,books,groups,scores,sources,session)
            result={"kind":"V113H7_DAILY_DIAGNOSTIC_ONLY","date":session,"parent_sha256":parent,
                "state_marker_sha256":pin,"source_capture_sha256":cap,"historical_ledger_sha256":ledger_parent,
                "new_signals":windows[-4:],"new_signal_windows":4,"research_windows":len(windows),
                "selected_paths":sum(w["selection_count"] for w in windows),
                "windows_sha256":g.digest(windows),"books_sha256":g.digest(books),"books":books,
                "endpoint_observed_windows":sum(z["endpoint_date_candidate"] is not None for z in books),
                "quote_liquidation_complete_windows":sum(z.get("quote_liquidation_complete",False) for z in books),
                "actual_fills":0,"settled_paths":0,"prospective_protocol_activated":False,
                "profitability_verified":False,"trade_authorized":False,"model_release":"BLOCKED"}
            target=work/(session+".json")
            if j<idx:require(target.is_file(),"SIGNAL_PRIOR_MISSING")
            parent=persist(target,result)
        return {**{k:z for k,z in result.items() if k not in ("books","new_signals")},"report_sha256":parent,
        "signal_ledger_advanced":True,"new_research_paths":sum(w["selection_count"] for w in windows[-4:])}

def synthetic_preflight(models):
    from tests.test_v113f1_checkpoint_resume import fixture
    cal,rec,chip,queue,template,_,_=fixture()
    state=(cal,rec,chip,queue);windows=[];books=[];sources={}
    for i,day in enumerate(h.c.schedule()[:6]):
        source=h.c.synthetic_source(template,day,i)
        state,groups,scores,_=h.transition(state,source,models,day,minimum=1)
        sources[day]=source
        windows,books=step(windows,books,groups,scores,sources,day)
    endpoints=sum(w["endpoint_date_candidate"] is not None for w in books)
    complete=sum(w.get("quote_liquidation_complete",False) for w in books)
    require(len(windows)==len(books)==24 and sum(w["selection_count"] for w in windows)==72
        and endpoints==complete==2 and all(w["settled"] is False and w["net_return"] is None
        and w["actual_fills"]==0 for w in books),"SYNTHETIC_LEDGER_SCOPE")
    return {"synthetic_sessions":6,"synthetic_signal_windows":24,"synthetic_selected_paths":72,
        "synthetic_endpoint_windows":endpoints,"synthetic_quote_liquidation_complete_windows":complete,
        "synthetic_frozen_model_replay":True,"synthetic_windows_sha256":g.digest(windows),
        "synthetic_books_sha256":g.digest(books)}

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--root",type=Path,required=True);p.add_argument("--output",type=Path)
    p.add_argument("--day");p.add_argument("--vault",type=Path)
    z=p.parse_args();root=z.root.absolute()
    require(bool(z.day)==bool(z.vault) and bool(z.output)!=bool(z.day),"MODE")
    now=lambda:datetime.now(timezone.utc)
    if z.day:h.intake.gate(z.day,now())
    paths,base,reg,sources,books=preflight(root)
    common={**base,"parent_preflight_sha256":PARENT_SHA,
        "historical_windows":20,"historical_paths":2856,"scheduled_sessions":18,
        "planned_new_signal_windows":72,"fixed_signal_workspace":WORK,
        "historical_ledger_exact_replay":True,"separate_window_scenarios":True,
        "new_signal_primary_arm_enabled":False,"actual_session_calendar_verified":False,
        "corporate_action_coverage_verified":False,"eligible_roster_verified":False,
        "real_cash_ledger_verified":False,"execution_verified":False,
        "live_scheduler_enabled":False,"prospective_protocol_activated":False,
        "profitability_verified":False,**{k:0 for k in d.ZERO},"actual_fills":0,"settled_paths":0,
        "trade_authorized":False,"model_release":"BLOCKED"}
    if z.day:
        _,models=v.load(paths["artifact"])
        from scripts.twse_archive_key_vault import load_archive_key_hex
        key=load_archive_key_hex(z.vault)
        try:secret=h.seed.secret_from_key(key)
        finally:del key
        try:result=run(root,paths,reg,sources,books,secret,models,z.day,now)
        finally:del secret
        result={**common,**result,"status":"V113H7_DATED_DIAGNOSTICS_COMPLETE","real_vaults_opened":1}
    else:
        out=z.output.absolute()
        require(out.parent==root and out.suffix==".json" and not out.exists() and not out.is_symlink(),"OUTPUT_SCOPE")
        _,models=v.load(paths["artifact"])
        synthetic=synthetic_preflight(models)
        result={**common,**synthetic,"status":"V113H7_DAILY_SIGNAL_PREFLIGHT_COMPLETE",
            "new_signal_windows":0,"new_research_paths":0,"real_vaults_opened":0,
            "signal_ledger_advanced":False}
        o.write(out,result);result={**result,"report_sha256":f.file_sha(out)}
        print(out)
    print(json.dumps(result,indent=2,allow_nan=False))

if __name__=="__main__":main()
