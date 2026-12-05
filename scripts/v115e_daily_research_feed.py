"""V115E: read-only publication of completed H8 daily research bundles.

Historical baseline remains separate. The daily signal ledger exposes only
the selected top-20% candidates, not the full encrypted feature cohort.
No vault access, new research run, network retrieval, or trading.
Local hashes establish consistency, not independent authentication.
"""
import argparse
from datetime import datetime,timezone
from http.server import ThreadingHTTPServer
import json
import math
from pathlib import Path
from scripts import v115d_research_performance as d
from scripts import v113h9_schedule_monitor as m

a=d.a;b=m.b
ASSET=Path(__file__).resolve().parent.parent/"app_v115"/"daily.html"
OK={"WAITING_SCHEDULE","DUE_MANUAL_RESEARCH_RUN","MISSED_SESSION_REVIEW",
    "LOW_DISK_REVIEW","CALENDAR_COMPLETE_REVIEW_NEXT_YEAR"}
WINDOW_FIELDS=("market","signal_date","horizon","selected_paths","status",
    "entry_date_candidate","endpoint_date_candidate","last_mark_date","last_quote_nav_cents",
    "hypothetical_final_equity_cents","hypothetical_net_return","hypothetical_closed_positions",
    "hypothetical_win_rate","hypothetical_profit_factor","hypothetical_max_drawdown")

def selected_groups(signals,day):
    a.require(len(signals)==4,"DAILY_SIGNAL_COUNT")
    result=[]
    for z,(market,horizon) in zip(signals,((x,h) for x in ("twse","tpex") for h in (5,20)),strict=True):
        n=z["cohort_rows"];rows=z["selected"]
        a.require(z["market"]==market and z["signal_date"]==day and z["horizon"]==horizon
            and type(n) is int and 10<=n<=10000
            and z["selection_count"]==len(rows)==math.ceil(n*.2)
            and b.g.digest(rows)==z["selected_sha256"] and z["primary_stride_arm"] is False,
            "DAILY_SIGNAL_SCOPE")
        ids=set();last=None;prev=None
        for i,r in enumerate(rows,1):
            sid=r["stock_id"];score=r["score"]
            a.require(set(r)=={"stock_id","rank","score"} and type(sid) is str
                and len(sid)==4 and sid.isascii() and sid.isdigit()
                and sid not in ("1589","1808") and sid not in ids
                and type(r["rank"]) is int and r["rank"]==i
                and type(score) in (int,float) and math.isfinite(score)
                and (last is None or score<last or score==last and sid>prev),"DAILY_RANK_SCOPE")
            ids.add(sid);last=score;prev=sid
        result.append({"market":market,"horizon":horizon,"cohort_rows":n,"selected":rows})
    a.require(result[0]["cohort_rows"]==result[1]["cohort_rows"] and
        result[2]["cohort_rows"]==result[3]["cohort_rows"],"DAILY_COHORT_SCOPE")
    return result

def empty(status):
    return {"status":status,"latest_completed_date":None,"completed_sessions":0,
        "selected_groups":[],"historical_windows":[],"daily_windows":[],
        "local_integrity_verified":False,"authenticated_checkpoint_verified":False,
        "full_rankings_available":False,"actual_fills":0,"settled_paths":0,
        "trade_authorized":False,"model_release":"BLOCKED"}

def safety(z):
    a.require(z["actual_fills"]==z["settled_paths"]==0 and
        z["profitability_verified"] is False and z["trade_authorized"] is False
        and z["model_release"]=="BLOCKED","DAILY_RELEASE_SCOPE")

def read_daily(root,now=lambda:datetime.now(timezone.utc)):
    try:
        m.parent(root)
        before=m.progress(root,now())
        status=before["status"]
        if status not in OK:return empty(status)
        day=before["latest_marker_date"]
        if day is None:return empty(status)
        p=m.safe_file(root/b.WORK/(day+".json"),root)
        pin=b.f.file_sha(p)
        r=b.read_pinned(p,pin,16*1024*1024)
        safety(r)
        a.require(r["date"]==day and r["bundle_complete"] is True
            and r["status"]=="V113H8_DATED_RESEARCH_BUNDLE_COMPLETE"
            and r["prospective_protocol_activated"] is False,"DAILY_BUNDLE_SCOPE")
        stage=b.stage_paths(root,day)
        hist=b.read_pinned(m.safe_file(stage[2],root),r["stage_pins"]["historical_ledger"],b.s.MAX_REPORT)
        sig=b.read_pinned(m.safe_file(stage[3],root),r["stage_pins"]["signal_ledger"],b.s.MAX_REPORT)
        safety(hist);safety(sig)
        a.require(hist["date"]==sig["date"]==day and
            hist["kind"]=="V113H6_HISTORICAL_LEDGER_SCENARIOS_ONLY" and
            sig["kind"]=="V113H7_DAILY_DIAGNOSTIC_ONLY" and
            sig["prospective_protocol_activated"] is False and
            hist["state_marker_sha256"]==sig["state_marker_sha256"]==r["stage_pins"]["state"] and
            hist["source_capture_sha256"]==sig["source_capture_sha256"]==r["stage_pins"]["capture"] and
            sig["historical_ledger_sha256"]==r["stage_pins"]["historical_ledger"],"DAILY_STAGE_SCOPE")
        a.require(b.g.digest(hist["windows"])==hist["windows_sha256"] and
            b.g.digest(sig["books"])==sig["books_sha256"],"DAILY_LEDGER_DIGEST")
        historical=b.summarize(hist["windows"]);daily=b.summarize(sig["books"])
        a.require(historical==r["historical"] and daily==r["daily_signals"] and
            historical["research_windows"]==20 and historical["selected_paths"]==2856 and
            daily["research_windows"]==4*before["completed_marker_sessions"],"DAILY_SUMMARY_SCOPE")
        groups=selected_groups(sig["new_signals"],day)
        a.require(sum(g["cohort_rows"] for g in groups)==r["new_research_score_rows"]
            ==2*r["new_research_feature_rows"] and
            sum(len(g["selected"]) for g in groups)==r["new_research_paths"],"DAILY_SCORE_COUNTS")
        after=m.progress(root,now())
        a.require(after["status"] in OK and after["latest_marker_date"]==day and
            after["completed_marker_sessions"]==before["completed_marker_sessions"] and
            b.f.file_sha(p)==pin,"DAILY_CHAIN_CHANGED")
        def windows(summary):
            return [{k:z[k] for k in WINDOW_FIELDS} for z in summary["windows"]]
        return {**empty(after["status"]),"latest_completed_date":day,
            "completed_sessions":after["completed_marker_sessions"],
            "selected_groups":groups,"historical_windows":windows(historical),
            "daily_windows":windows(daily),"local_integrity_verified":True}
    except (ValueError,KeyError,TypeError,OSError,ArithmeticError,IndexError):
        return empty("INTEGRITY_REVIEW")

def handler(root,snapshot,html,port):
    parent=a.handler(snapshot,html,port)
    class Handler(parent):
        def do_GET(self):
            if self.path!="/api/research":return super().do_GET()
            if self.headers.get("Host") not in {f"127.0.0.1:{port}",f"localhost:{port}"} or self.headers.get("Sec-Fetch-Site")=="cross-site":
                return super().do_GET()
            # Re-read the completed daily feed on every explicit browser refresh.
            data=json.dumps({**snapshot,"daily":read_daily(root)},ensure_ascii=False,
                allow_nan=False,separators=(",",":")).encode("utf-8")
            return self.response(200,data,"application/json; charset=utf-8")
    return Handler

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--root",type=Path,required=True)
    p.add_argument("--port",type=int,default=8767)
    p.add_argument("--check",action="store_true")
    z=p.parse_args();a.require(1024<=z.port<=65535,"PORT_SCOPE")
    root=z.root.absolute();snapshot=d.load(root);html=ASSET.read_bytes()
    a.require(0<len(html)<=256*1024,"UI_SCOPE")
    feed=read_daily(root)
    print(json.dumps({"status":"V115E_DAILY_FEED_READY","historical_date":snapshot["source_date"],
        "historical_score_rows":snapshot["score_rows"],"daily":{k:v for k,v in feed.items()
        if k not in ("selected_groups","historical_windows","daily_windows")},
        "trade_authorized":False,"model_release":"BLOCKED"},ensure_ascii=False,indent=2),flush=True)
    if z.check:return
    with ThreadingHTTPServer(("127.0.0.1",z.port),handler(root,snapshot,html,z.port)) as server:
        print(f"V115E http://127.0.0.1:{z.port}/ (Ctrl+C to stop)",flush=True)
        try:server.serve_forever()
        except KeyboardInterrupt:pass

if __name__=="__main__":main()
