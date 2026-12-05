"""V113E.1: observed entry candidate evidence and synthetic cost arithmetic.

Replays the exact registry and all 45 pinned source receipts. No actual
fills, endpoint outcomes, forecasts, trading, or external requests.
Cost arithmetic is a hypothetical continuous-share scenario, not a
cash ledger or a verified fee schedule.
"""
import argparse
from collections import Counter
from decimal import Decimal, localcontext
import hashlib
import json
from pathlib import Path
from scripts import v113e_settlement_research_registry as e

d=e.d;v=e.v;a=d.a;require=e.require
REGISTRY_SHA="bf0bea496f4dde710c4898a6ab073dff29709d04954183824af6936a3ffb2d48"
COSTS=(10,25,50)
# Explicit research assumptions, not broker quotes or verified tax law.
FEE=Decimal("0.001425")
SELL_TAX=Decimal("0.003")

def scenario_net(open_price,close_price,bps):
    require(type(bps) is int and bps in COSTS,"COST_SCENARIO")
    require(all(type(x) in (int,float,Decimal) for x in (open_price,close_price)),"PRICE_TYPE")
    o,c=map(lambda x:Decimal(str(x)),(open_price,close_price))
    require(o.is_finite() and c.is_finite() and o>0 and c>0,"POSITIVE_PRICE")
    with localcontext() as ctx:
        ctx.prec=34
        slip=Decimal(bps)/10000
        paid=o*(1+slip)*(1+FEE)
        received=c*(1-slip)*(1-FEE-SELL_TAX)
        return received/paid-1

def quote(m,s,source):
    k=m,s;p=source["prices"]
    bar=p["twse","quote"].get(k) if m=="twse" else a.full.signal_bar(
        p["tpex","full"].get(k),p["tpex","regular"].get(k))
    if bar is None:return None
    require((bar["market"],bar["stock_id"])==k,"QUOTE_IDENTITY")
    o,h,l,c=a.w.tech.scaled_prices(bar)
    require(0<l<=min(o,c)<=max(o,c)<=h and type(bar["volume"]) is int
        and bar["volume"]>0,"QUOTE_VALUES")
    return {"open_price_units":o,"close_price_units":c,"volume_shares":bar["volume"]}

def inspect_window(window,sources):
    m=window["market"];day=window["signal_date"];entry=window["entry_date_candidate"]
    require(m in a.MARKETS and day in d.DATES and window["endpoint_date_candidate"] is None
        and window["settled"] is False and window["net_return"] is None,"WINDOW_SCOPE")
    i=d.DATES.index(day)
    require(entry==(d.DATES[i+1] if i+1<len(d.DATES) else None),"ENTRY_DATE")
    require(len(window["selected"])==window["selection_count"]
        and v.a.digest(window["selected"])==window["selected_sha256"],"SELECTION_PIN")
    rows=[]
    for selected in window["selected"]:
        s=selected["stock_id"];key=m,s
        base={"stock_id":s,"rank":selected["rank"],"entry_quote":None,
              "observed_action_dates":[],"observed_missing_quote_dates":[],
              "actual_fill_verified":False,"endpoint_observed":False,"net_return":None}
        if entry is None:
            rows.append({**base,"status":"ENTRY_SESSION_NOT_OBSERVED"})
            continue
        observed=d.DATES[i+1:]
        actions=[x for x in observed if key in sources[x]["affected"]]
        bars={x:quote(m,s,sources[x]) for x in observed}
        missing=[x for x in observed if bars[x] is None]
        status=("OBSERVED_ACTION_REVIEW" if actions else "ENTRY_QUOTE_MISSING" if entry in missing
            else "OBSERVED_PATH_GAP_REVIEW" if missing else "OPEN_QUOTE_CANDIDATE_ONLY")
        rows.append({**base,"entry_quote":bars[entry],"observed_action_dates":actions,
            "observed_missing_quote_dates":missing,"status":status})
    return {"market":m,"signal_date":day,"horizon":window["horizon"],
        "entry_date_candidate":entry,"selected_sha256":window["selected_sha256"],
        "primary_stride_arm":window["primary_stride_arm"],"path_count":len(rows),
        "counts":dict(Counter(x["status"] for x in rows)),"rows":rows,
        "rows_sha256":v.a.digest(rows),"settled":False,"net_return":None}

def run(registry,inference,features,artifact,folder):
    saved=v.c.b.a.pinned(registry,REGISTRY_SHA,4*1024*1024)
    replay=e.run(inference,features,artifact)
    require(v.a.digest(saved)==v.a.digest(replay),"REGISTRY_EXACT_REPLAY")
    sources=a.load_week(folder)
    windows=[inspect_window(w,sources) for w in saved["windows"]]
    counts=Counter()
    for w in windows:counts.update(w["counts"])
    require(len(windows)==20 and sum(counts.values())==2856
        and counts["ENTRY_SESSION_NOT_OBSERVED"]==566,"PATH_CONSERVATION")
    return {"status":"V113E1_ENTRY_EVIDENCE_AUDIT_COMPLETE",
        "registry_sha256":REGISTRY_SHA,"week_source_sha256":a.WEEK_SHA,
        "registry_exact_replay":True,"source_candidates_replayed":45,
        "observation_cutoff":e.ASOF,"research_windows":20,"selected_paths":2856,
        "entry_session_observed_paths":2290,"entry_session_not_observed_paths":566,
        "counts":dict(counts),"windows":windows,"windows_sha256":v.a.digest(windows),
        "cost_scenario":{"fee_per_side_assumed":str(FEE),"sell_tax_assumed":str(SELL_TAX),
            "slippage_bps_per_side":list(COSTS),"primary_bps":25,
            "continuous_share_scenario":True,"minimum_fee_rounding_included":False,
            "verified_actual_fee_schedule":False,
            "synthetic_flat_price_net_returns":{str(b):str(scenario_net(100,100,b)) for b in COSTS}},
        "historical_replay_only":True,"official_calendar_verified":False,
        "eligible_roster_verified":False,"corporate_action_coverage_verified":False,
        "execution_verified":False,"actual_fills":0,"settled_windows":0,"settled_paths":0,
        "profitability_verified":False,"prospective_protocol_activated":False,
        "historical_archives_opened":0,"real_vaults_opened":0,
        **{k:0 for k in d.ZERO},"trade_authorized":False,"model_release":"BLOCKED"}

def main():
    p=argparse.ArgumentParser(description=__doc__)
    for name in ("root","registry","inference","features","artifact","sources","output"):
        p.add_argument("--"+name,type=Path,required=True)
    x=p.parse_args();root=x.root.absolute();out=x.output.absolute()
    inputs=[q.absolute() for q in (x.registry,x.inference,x.features,x.artifact)]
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
