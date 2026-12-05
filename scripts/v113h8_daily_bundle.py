"""V113H.8: one dated research invocation and per-window performance report.

Uses H5/H6/H7 unchanged. One in-memory key per invocation, no stored password,
no scheduler, no trading. H8 lock serializes H8 calls; each underlying stage
retains its own H5 lock. Do not run standalone older stages concurrently.
"""
import argparse
from contextlib import contextmanager
from datetime import datetime,timezone
from pathlib import Path
import json
import math
import shutil
from scripts import v113h7_daily_signal_ledger as s

h=s.h;l=s.l;o=s.o;g=s.g;v=s.v;f=s.f;require=s.require
PARENT_NAME="v113h7-daily-signal-20261205-155943-144.json"
PARENT_SHA="062b1b731fb79fe0ed87a7b13c119ce943a81ede7dd71c1d786df623c923b029"
WORK="v113h8-daily-bundles"

def preflight(root):
    paths,base,reg,history,old=s.preflight(root)
    p=v.c.b.a.pinned(root/PARENT_NAME,PARENT_SHA,1024*1024)
    require(p["status"]=="V113H7_DAILY_SIGNAL_PREFLIGHT_COMPLETE"
        and p["synthetic_frozen_model_replay"] is True and p["synthetic_sessions"]==6
        and p["synthetic_signal_windows"]==24 and p["synthetic_selected_paths"]==72
        and p["synthetic_quote_liquidation_complete_windows"]==2
        and p["historical_ledger_exact_replay"] is True
        and p["new_signal_windows"]==0 and p["signal_ledger_advanced"] is False
        and p["model_release"]=="BLOCKED","PARENT_SCOPE")
    _,models=v.load(paths["artifact"])
    synthetic=s.synthetic_preflight(models)
    require(all(p[k]==z for k,z in synthetic.items()),"SYNTHETIC_REPLAY_DRIFT")
    return paths,base,reg,history,old,models,synthetic

def window_summary(book):
    require(book["rows_sha256"]==g.digest(book["rows"])
        and book["path_count"]==len(book["rows"])
        and book["settled"] is False and book["net_return"] is None
        and book["actual_fills"]==0,"BOOK_SCOPE")
    initial=book["initial_cents"]
    require(g.positive_int(initial),"INITIAL_CAPITAL")
    curve=book["quote_nav_curve"]
    values=[z["quote_nav_cents"] for z in curve]
    require(all(z is None or type(z) is int and z>=0 for z in values),"NAV_SCOPE")
    endpoint=book["endpoint_date_candidate"]
    complete=book.get("quote_liquidation_complete",False)
    final=book.get("hypothetical_final_equity_cents")
    require(type(complete) is bool and complete==(final is not None)
        and (not complete or endpoint is not None and type(final) is int and final>=0),"ENDPOINT_SCOPE")
    status=("QUOTE_LIQUIDATION_COMPLETE" if complete else "ENDPOINT_REVIEW" if endpoint is not None
        else "ENTRY_PENDING" if book["entry_date_candidate"] is None
        else "MARK_REVIEW" if not values or any(z is None for z in values) else "HOLDING_PENDING")
    pnl=[];dd=None;win=None;pf=None;net=None
    if complete:
        require(values and all(z is not None for z in values),"COMPLETE_NAV_SCOPE")
        rows=book["rows"]
        require(all(type(r["hypothetical_closed_pnl_cents"]) is int
            and type(r["hypothetical_quantity"]) is int and r["hypothetical_quantity"]>=0 for r in rows),"PNL_SCOPE")
        require(final==initial+sum(r["hypothetical_closed_pnl_cents"] for r in rows),"PNL_CONSERVATION")
        pnl=[r["hypothetical_closed_pnl_cents"] for r in rows if r["hypothetical_quantity"]>0]
        net=final/initial-1
        require(book["hypothetical_net_return"]==net,"NET_RETURN_DRIFT")
        if pnl:win=sum(z>0 for z in pnl)/len(pnl)
        loss=-sum(z for z in pnl if z<0)
        if loss:pf=sum(z for z in pnl if z>0)/loss
        peak=initial;dd=0.
        # Replace the final close mark with net liquidation equity, so the
        # last day includes assumed sell costs. Earlier marks remain unchanged.
        for value in [*values[:-1],final]:
            peak=max(peak,value);dd=max(dd,1-value/peak)
    return {"market":book["market"],"signal_date":book["signal_date"],
        "horizon":book["horizon"],"primary_stride_arm":book["primary_stride_arm"],
        "selected_paths":book["path_count"],"status":status,
        "entry_date_candidate":book["entry_date_candidate"],"endpoint_date_candidate":endpoint,
        "last_mark_date":curve[-1]["date"] if curve else None,
        "last_quote_nav_cents":values[-1] if values else None,
        "hypothetical_final_equity_cents":final,"hypothetical_net_return":net,
        "hypothetical_closed_positions":len(pnl),"hypothetical_win_rate":win,
        "hypothetical_profit_factor":pf,"hypothetical_max_drawdown":dd}

def summarize(books):
    rows=[window_summary(w) for w in books]
    keys=[(r["market"],r["signal_date"],r["horizon"]) for r in rows]
    require(len(keys)==len(set(keys)),"DUPLICATE_WINDOW")
    counts={}
    for row in rows:
        k=row["status"];counts[k]=counts.get(k,0)+1
    return {"research_windows":len(rows),"selected_paths":sum(r["selected_paths"] for r in rows),
        "status_counts":counts,"windows":rows,"windows_sha256":g.digest(rows),
        "portfolio_return":None,"aggregate_sharpe":None,"overlapping_windows_not_aggregated":True}

@contextmanager
def lock(root):
    q=root/(WORK+".lock");q.mkdir(exist_ok=False)
    try:yield
    finally:q.rmdir()

def read_pinned(path,pin,limit):
    require(path.is_file() and not v.p._is_reparse(path),"STAGE_FILE_SCOPE")
    return v.c.b.a.pinned(path,pin,limit)

def stage_paths(root,day):
    return (root/h.WORK/day/"sources"/"report.json",root/h.WORK/day/"state"/"report.json",
        root/l.WORK/(day+".json"),root/s.WORK/(day+".json"))

def check_previous(root,work,idx):
    names=sorted(q.name for q in work.iterdir())
    days=h.c.schedule()
    require(names==[z+".json" for z in days[:len(names)]] and len(names) in (idx,idx+1),"BUNDLE_DATE_GAP")
    parent=PARENT_SHA
    for day in days[:idx]:
        q=work/(day+".json")
        require(q.is_file() and not v.p._is_reparse(q),"BUNDLE_PARENT_SCOPE")
        r=o.read(q)
        require(r["status"]=="V113H8_DATED_RESEARCH_BUNDLE_COMPLETE" and r["date"]==day
            and r["parent_bundle_sha256"]==parent and r["model_release"]=="BLOCKED"
            and r["trade_authorized"] is False,"BUNDLE_PARENT")
        pins=r["stage_pins"]
        for path,k in zip(stage_paths(root,day),("capture","state","historical_ledger","signal_ledger"),strict=True):
            require(path.is_file() and not v.p._is_reparse(path) and f.file_sha(path)==pins[k],"PRIOR_STAGE_DRIFT")
        parent=f.file_sha(q)
    return parent

def stages(root,paths,reg,history,old,secret,models,day,now):
    state=h.advance_one(root,paths,secret,models,day,now)
    hist,hpin=l.run(root,paths,reg,history,old,secret,models,day,now)
    sig=s.run(root,paths,reg,history,old,secret,models,day,now)
    require(state["date"]==hist["date"]==sig["date"]==day
        and state["authenticated_checkpoint_readback"] is True
        and state["state_marker_sha256"]==hist["state_marker_sha256"]==sig["state_marker_sha256"]
        and state["source_capture_sha256"]==hist["source_capture_sha256"]==sig["source_capture_sha256"]
        and sig["historical_ledger_sha256"]==hpin,"STAGE_BINDING")
    pins={"capture":state["source_capture_sha256"],"state":state["state_marker_sha256"],
        "historical_ledger":hpin,"signal_ledger":sig["report_sha256"]}
    raw=[read_pinned(p,pins[k],s.MAX_REPORT) for p,k in zip(stage_paths(root,day),pins,strict=True)]
    require(raw[2]["windows_sha256"]==g.digest(raw[2]["windows"])
        and raw[3]["books_sha256"]==g.digest(raw[3]["books"]),"LEDGER_DIGEST")
    historical=summarize(raw[2]["windows"]);signals=summarize(raw[3]["books"])
    require(historical["research_windows"]==20 and historical["selected_paths"]==2856
        and signals["research_windows"]==4*(h.c.schedule().index(day)+1)
        and sig["new_signal_windows"]==4 and state["new_research_score_rows"]==2*state["new_research_feature_rows"],
        "BUNDLE_COUNTS")
    return {"stage_pins":pins,"historical":historical,"daily_signals":signals,
        "new_research_feature_rows":state["new_research_feature_rows"],
        "new_research_score_rows":state["new_research_score_rows"],
        "new_signal_windows":4,"new_research_paths":sig["new_research_paths"],
        "original_capture_attempts":9,"http_requests":None}

def run(root,paths,reg,history,old,secret,models,day,now):
    h.intake.gate(day,now());idx=h.c.schedule().index(day)
    require(shutil.disk_usage(root).free>o.MIN_FREE,"FREE_SPACE")
    with lock(root):
        work=root/WORK
        if not work.exists():work.mkdir(exist_ok=False)
        o.safe_dir(work)
        parent=check_previous(root,work,idx)
        data=stages(root,paths,reg,history,old,secret,models,day,now)
        result={**data,"status":"V113H8_DATED_RESEARCH_BUNDLE_COMPLETE","date":day,
            "parent_bundle_sha256":parent,"bundle_complete":True,"actual_fills":0,"settled_paths":0,
            "prospective_protocol_activated":False,"profitability_verified":False,
            "live_scheduler_enabled":False,"trade_authorized":False,"model_release":"BLOCKED"}
        pin=s.persist(work/(day+".json"),result)
        return result,pin

def synthetic_summary(models):
    from tests.test_v113f1_checkpoint_resume import fixture
    cal,rec,chip,queue,template,_,_=fixture()
    state=(cal,rec,chip,queue);windows=[];books=[];sources={}
    for i,day in enumerate(h.c.schedule()[:6]):
        source=h.c.synthetic_source(template,day,i)
        state,groups,scores,_=h.transition(state,source,models,day,minimum=1)
        sources[day]=source;windows,books=s.step(windows,books,groups,scores,sources,day)
    summary=summarize(books)
    require(summary["research_windows"]==24 and summary["selected_paths"]==72
        and summary["status_counts"]=={"QUOTE_LIQUIDATION_COMPLETE":2,"HOLDING_PENDING":18,"ENTRY_PENDING":4},
        "SYNTHETIC_SUMMARY")
    return summary

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--root",type=Path,required=True);p.add_argument("--output",type=Path)
    p.add_argument("--day");p.add_argument("--vault",type=Path)
    z=p.parse_args();root=z.root.absolute()
    require(bool(z.day)==bool(z.vault) and bool(z.output)!=bool(z.day),"MODE")
    now=lambda:datetime.now(timezone.utc)
    if z.day:h.intake.gate(z.day,now())
    paths,base,reg,history,old,models,synthetic=preflight(root)
    if z.day:
        from scripts.twse_archive_key_vault import load_archive_key_hex
        key=load_archive_key_hex(z.vault)
        try:secret=h.seed.secret_from_key(key)
        finally:del key
        try:result,pin=run(root,paths,reg,history,old,secret,models,z.day,now)
        finally:del secret
        print(json.dumps({**result,"report_sha256":pin},indent=2,allow_nan=False))
    else:
        out=z.output.absolute()
        require(out.parent==root and out.suffix==".json" and not out.exists() and not out.is_symlink(),"OUTPUT_SCOPE")
        result={**base,**synthetic,"status":"V113H8_DAILY_BUNDLE_PREFLIGHT_COMPLETE",
            "parent_sha256":PARENT_SHA,"artifact_sha256":v.ARTIFACT_SHA,
            "synthetic_performance":synthetic_summary(models),"fixed_bundle_workspace":WORK,
            "historical_windows":20,"historical_paths":2856,"scheduled_sessions":18,
            "bundle_complete":False,"real_vaults_opened":0,"live_scheduler_enabled":False,
            "actual_session_calendar_verified":False,"corporate_action_coverage_verified":False,
            "eligible_roster_verified":False,"real_cash_ledger_verified":False,
            "prospective_protocol_activated":False,"profitability_verified":False,
            **{k:0 for k in h.d.ZERO},"actual_fills":0,"settled_paths":0,
            "trade_authorized":False,"model_release":"BLOCKED"}
        o.write(out,result)
        print(json.dumps({**{k:z for k,z in result.items() if k!="synthetic_performance"},
            "synthetic_status_counts":result["synthetic_performance"]["status_counts"],
            "report_sha256":f.file_sha(out)},indent=2,allow_nan=False));print(out)

if __name__=="__main__":main()
