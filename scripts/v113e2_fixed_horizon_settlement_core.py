"""V113E.2 fixed-horizon quote scenario core, offline historical audit.

The pure core accepts an explicit candidate session sequence. The CLI only
admits the already pinned five past sessions; future sessions are exercised
by synthetic tests, not inferred from weekdays or fetched. Quote scenarios
are not fills, total returns, cash-ledger returns or prospective evidence.
"""
import argparse
from collections import Counter
from datetime import date
from decimal import Decimal, localcontext
import hashlib
import json
from pathlib import Path
from scripts import v113e1_entry_evidence_audit as p

e=p.e;d=p.d;v=p.v;a=p.a;require=p.require
EVIDENCE_SHA="40963041fdf36ed2a87ea913f89cfbc9375e2dd3a093cd1b75fdff35cfccac4c"

def candidate_sessions(sessions,sources):
    days=tuple(sessions)
    require(5<=len(days)<=366 and days[:5]==tuple(d.DATES)
        and all(type(x) is str and date.fromisoformat(x).isoformat()==x for x in days)
        and list(days)==sorted(set(days)) and set(sources)==set(days),"CANDIDATE_SESSION_SCOPE")
    return days

def evaluate_window(w,sessions,sources):
    days=candidate_sessions(sessions,sources)
    m=w["market"];signal=w["signal_date"];h=w["horizon"]
    require(m in a.MARKETS and signal in d.DATES and type(h) is int and h in (5,20)
        and w["entry_session_offset"]==1 and w["endpoint_session_offset"]==h
        and w["settled"] is False and w["net_return"] is None
        and w["endpoint_date_candidate"] is None
        and w["missing_outcome_policy"]=="WINDOW_NET_UNKNOWN_NO_IMPUTATION","WINDOW_SCOPE")
    i=days.index(signal)
    entry=days[i+1] if i+1<len(days) else None
    endpoint=days[i+h] if i+h<len(days) else None
    require(w["entry_date_candidate"]==(d.DATES[i+1] if i+1<len(d.DATES) else None),
        "ORIGINAL_ENTRY_DATE")
    selected=w["selected"]
    require(len(selected)==w["selection_count"]>0
        and v.a.digest(selected)==w["selected_sha256"]
        and len({r["stock_id"] for r in selected})==len(selected)
        and all(r["rank"]==j+1 and type(r["stock_id"]) is str and len(r["stock_id"])==4
            and r["stock_id"].isascii() and r["stock_id"].isdigit()
            and r["stock_id"] not in ("1589","1808") for j,r in enumerate(selected)),"SELECTION_PIN")
    observed=days[i+1:i+h+1]
    rows=[]
    for r in selected:
        s=r["stock_id"];key=m,s
        actions=[day for day in observed if key in sources[day]["affected"]]
        bars={day:p.quote(m,s,sources[day]) for day in observed}
        missing=[day for day in observed if bars[day] is None]
        o=bars[entry]["open_price_units"] if entry is not None and bars[entry] is not None else None
        c=bars[endpoint]["close_price_units"] if endpoint is not None and bars[endpoint] is not None else None
        net=None
        if actions:status="OBSERVED_ACTION_REVIEW"
        elif missing:status="OBSERVED_QUOTE_GAP_REVIEW"
        elif entry is None:status="ENTRY_SESSION_NOT_OBSERVED"
        elif endpoint is None:status="PENDING_ENDPOINT"
        else:
            status="QUOTE_SCENARIO_COMPLETE"
            net={str(b):str(p.scenario_net(o,c,b)) for b in p.COSTS}
        rows.append({"stock_id":s,"rank":r["rank"],"status":status,
            "entry_open_units":o,"endpoint_close_units":c,
            "observed_action_dates":actions,"observed_missing_quote_dates":missing,
            "scenario_net_returns":net,"actual_fill_verified":False})
    counts=Counter(r["status"] for r in rows)
    complete=counts["QUOTE_SCENARIO_COMPLETE"]==len(rows)
    aggregate=None
    if complete:
        with localcontext() as ctx:
            ctx.prec=34
            aggregate={str(b):str(sum(Decimal(r["scenario_net_returns"][str(b)])
                for r in rows)/len(rows)) for b in p.COSTS}
    return {"market":m,"signal_date":signal,"horizon":h,
        "selected_sha256":w["selected_sha256"],"primary_stride_arm":w["primary_stride_arm"],
        "entry_date_candidate":entry,"endpoint_date_candidate":endpoint,
        "observed_holding_sessions":len(observed),"required_holding_sessions":h,
        "path_count":len(rows),"counts":dict(counts),"scenario_complete":complete,
        "equal_weight_quote_scenario_net_returns":aggregate,
        "settled":False,"net_return":None,"rows":rows,"rows_sha256":v.a.digest(rows)}

def run(evidence,registry,inference,features,artifact,folder):
    saved=v.c.b.a.pinned(evidence,EVIDENCE_SHA,8*1024*1024)
    replay=p.run(registry,inference,features,artifact,folder)
    require(v.a.digest(saved)==v.a.digest(replay),"EVIDENCE_EXACT_REPLAY")
    require(saved["counts"]=={"ENTRY_QUOTE_MISSING":1,"ENTRY_SESSION_NOT_OBSERVED":566,
        "OBSERVED_ACTION_REVIEW":5,"OBSERVED_PATH_GAP_REVIEW":1,"OPEN_QUOTE_CANDIDATE_ONLY":2283}
        and saved["windows_sha256"]==v.a.digest(saved["windows"])
        and saved["settled_paths"]==0 and saved["execution_verified"] is False
        and saved["profitability_verified"] is False,"EVIDENCE_SCOPE")
    reg=v.c.b.a.pinned(registry,p.REGISTRY_SHA,4*1024*1024)
    sources=a.load_week(folder)
    windows=[evaluate_window(w,d.DATES,sources) for w in reg["windows"]]
    counts=Counter()
    for w,old in zip(windows,saved["windows"],strict=True):
        require(w["selected_sha256"]==old["selected_sha256"]
            and w["path_count"]==old["path_count"],"WINDOW_IDENTITY")
        for row,prior in zip(w["rows"],old["rows"],strict=True):
            require(row["stock_id"]==prior["stock_id"] and row["rank"]==prior["rank"]
                and row["observed_action_dates"]==prior["observed_action_dates"]
                and row["observed_missing_quote_dates"]==prior["observed_missing_quote_dates"]
                and row["entry_open_units"]==(prior["entry_quote"]["open_price_units"]
                    if prior["entry_quote"] is not None else None),"PATH_EVIDENCE_DRIFT")
        counts.update(w["counts"])
    require(len(windows)==20 and counts==Counter({"PENDING_ENDPOINT":2283,
        "ENTRY_SESSION_NOT_OBSERVED":566,"OBSERVED_ACTION_REVIEW":5,
        "OBSERVED_QUOTE_GAP_REVIEW":2})
        and all(w["endpoint_date_candidate"] is None and not w["scenario_complete"]
            and w["equal_weight_quote_scenario_net_returns"] is None for w in windows),"NO_PREMATURE_SETTLEMENT")
    return {"status":"V113E2_FIXED_HORIZON_CORE_PENDING_AUDIT_COMPLETE",
        "entry_evidence_sha256":EVIDENCE_SHA,"registry_sha256":p.REGISTRY_SHA,
        "week_source_sha256":a.WEEK_SHA,"exact_evidence_replay":True,
        "observation_cutoff":e.ASOF,"research_windows":20,"selected_paths":2856,
        "counts":dict(counts),"windows":windows,"windows_sha256":v.a.digest(windows),
        "scenario_complete_windows":0,"scenario_complete_paths":0,
        "actual_fills":0,"settled_windows":0,"settled_paths":0,
        "official_calendar_verified":False,"corporate_action_coverage_verified":False,
        "eligible_roster_verified":False,"historical_availability_verified":False,
        "actual_transaction_costs_verified":False,"execution_verified":False,
        "historical_replay_only":True,"profitability_verified":False,
        "prospective_protocol_activated":False,"cash_ledger_verified":False,
        "historical_archives_opened":0,"real_vaults_opened":0,
        **{k:0 for k in d.ZERO},"trade_authorized":False,"model_release":"BLOCKED"}

def main():
    p0=argparse.ArgumentParser(description=__doc__)
    for name in ("root","evidence","registry","inference","features","artifact","sources","output"):
        p0.add_argument("--"+name,type=Path,required=True)
    x=p0.parse_args();root=x.root.absolute();out=x.output.absolute()
    inputs=[q.absolute() for q in (x.evidence,x.registry,x.inference,x.features,x.artifact)]
    folder=x.sources.absolute()
    require(all(q.parent==root for q in inputs+[out,folder])
        and not any(v.p._is_reparse(q) or not q.is_dir() or (q/".git").exists()
            for q in (root,*root.parents,folder))
        and not any(v.p._is_reparse(q) for q in inputs)
        and out.suffix==".json" and not out.exists() and not out.is_symlink(),"PRIVATE_SCOPE")
    report=run(*inputs,folder)
    raw=a.e.t.json_bytes(report);require(len(raw)<=8*1024*1024,"OUTPUT_SIZE")
    a.e.t.write_once(out,raw)
    print(json.dumps({**report,"windows":[{k:z for k,z in w.items() if k!="rows"} for w in report["windows"]],
        "report_sha256":hashlib.sha256(raw).hexdigest()},indent=2,allow_nan=False))
    print(out)

if __name__=="__main__":main()
