"""Read-only per-window hypothetical capital and position dashboard.

No pooling of overlapping windows; never substitute zero for unknown outcomes.
The baseline has no observed exits. Future daily reports require a separate
validated integration; this module deliberately uses only the pinned baseline.
"""
import argparse
from http.server import ThreadingHTTPServer
import json
from pathlib import Path
from scripts import v115c_watchlist as c

a=c.a
ASSET=Path(__file__).resolve().parent.parent/"app_v115"/"performance.html"
LEDGER="v113g1-historical-ledger-20261205-133852-094.json"
PIN="8b7688b0f79628d4b9a9e5940b3fb2835a6f54ad6e0829c84acffbafc5c011ea"

def project(ledger,bundle):
    a.require(ledger["status"]=="V113G1_HISTORICAL_LEDGER_PREFLIGHT_COMPLETE"
        and ledger["historical_replay_only"] is True
        and ledger["overlapping_windows_not_aggregated"] is True
        and ledger["real_cash_ledger_verified"] is False
        and ledger["profitability_verified"] is False and ledger["trade_authorized"] is False
        and ledger["actual_fills"]==ledger["settled_paths"]==0
        and ledger["model_release"]=="BLOCKED","LEDGER_SCOPE")
    books=ledger["windows"]
    a.require(bundle.g.digest(books)==ledger["windows_sha256"],"LEDGER_DIGEST")
    summary=bundle.summarize(books)
    a.require(summary["research_windows"]==20 and summary["selected_paths"]==2856
        and summary["portfolio_return"] is None and summary["aggregate_sharpe"] is None
        and sum(w["selected_paths"] for w in summary["windows"] if w["entry_date_candidate"] is None)==566,
        "LEDGER_COUNTS")
    windows=[]
    for w,s in zip(books,summary["windows"],strict=True):
        a.require(w["market"] in ("twse","tpex") and w["signal_date"] in a.DATES
            and w["horizon"] in (5,20) and w["initial_cents"]==100_000_000 and w["bps"]==25
            and w["endpoint_date_candidate"] is None and s["hypothetical_net_return"] is None
            and s["hypothetical_win_rate"] is None and s["hypothetical_max_drawdown"] is None,
            "BASELINE_ONLY")
        rows=[]
        for r in w["rows"]:
            a.require(r["actual_fill_verified"] is False and r["settled"] is False
                and r["realized_pnl_cents"] is None,"POSITION_SCOPE")
            last=r["marks"][-1] if r["marks"] else None
            rows.append({k:r[k] for k in ("stock_id","rank","budget_cents",
                "hypothetical_quantity","hypothetical_cost_cents","entry_candidate_status",
                "core_status")} | {"last_mark_date":last["date"] if last else None,
                "last_mark_cents":last["market_value_cents"] if last else None})
        windows.append({**s,"initial_cents":w["initial_cents"],"bps":w["bps"],
            "candidate_cash_cents":w["candidate_cash_cents"],"curve":w["quote_nav_curve"],
            "positions":rows})
    return {"as_of":a.DATES[-1],"research_windows":20,"selected_paths":2856,
        "pending_entry_paths":566,"complete_windows":0,"actual_fills":0,"settled_paths":0,
        "portfolio_return":None,"aggregate_sharpe":None,"profitability_verified":False,
        "overlapping_windows_not_aggregated":True,"windows":windows}

def load(root):
    from scripts import v113h8_daily_bundle as b
    s=c.load(root)
    ledger=b.v.c.b.a.pinned(a.safe_path(root/LEDGER),PIN,a.LIMIT)
    performance=project(ledger,b)
    return {**s,"performance":performance,"performance_source":"PINNED_HISTORICAL_LEDGER_ONLY"}

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--root",type=Path,required=True)
    p.add_argument("--port",type=int,default=8767)
    p.add_argument("--check",action="store_true")
    z=p.parse_args();a.require(1024<=z.port<=65535,"PORT_SCOPE")
    snapshot=load(z.root.absolute());html=ASSET.read_bytes()
    a.require(0<len(html)<=256*1024,"UI_SCOPE")
    report={k:v for k,v in snapshot.items() if k not in ("groups","performance")}
    report["performance"]={k:v for k,v in snapshot["performance"].items() if k!="windows"}
    print(json.dumps(report,ensure_ascii=False,indent=2),flush=True)
    if z.check:
        print("V115D_PERFORMANCE_CHECK_COMPLETE",flush=True);return
    with ThreadingHTTPServer(("127.0.0.1",z.port),a.handler(snapshot,html,z.port)) as server:
        print(f"V115D http://127.0.0.1:{z.port}/ (Ctrl+C to stop)",flush=True)
        try:server.serve_forever()
        except KeyboardInterrupt:pass

if __name__=="__main__":main()
