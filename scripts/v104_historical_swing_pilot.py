"""Bounded price/volume-only historical pilot on the pinned encrypted snapshot.

First eligible fresh breakout in each predeclared five-session search block,
per saved stock. 120-session common observation window, no overlapping search
blocks within a stock. This is not the full integrated V102/V103 strategy.
"""
import argparse
from collections import Counter, defaultdict
from pathlib import Path
from decimal import Decimal as D
import json
from scripts import v95_wave_structure_research as wave
from scripts import v97_trend_entry_research as entry
from scripts import v104_matched_swing_backtest as matched
from scripts.v51_research_snapshot import verify,NAME,BASELINE
from scripts.v51_technical_research import SNAPSHOT_HASH
from scripts.v51_issuer_depth import load_frozen_calendar
from scripts.v51_expanded_cash_evidence import frozen_events,FINAL_HASH
from scripts.v51_continuation_seed import _is_reparse

WARMUP=180
SEARCH=5
COMMON=120
COSTS={"buy_cost":".001425","sell_cost":".004425","slippage":".001"}

def anchors(cal):
    return list(range(WARMUP-1,len(cal)-COMMON-SEARCH+1,COMMON+SEARCH))

def bar(row):
    m,s,d,signature=row
    o,h,l,c,v=map(int,signature.split(","))
    return {"date":d,"open":str(D(o)/10000),"high":str(D(h)/10000),
            "low":str(D(l)/10000),"close":str(D(c)/10000),"volume":v,
            "assumed_fillable":True}

def scan(cal,lookup,events):
    counts=Counter()
    found=[]
    for a in anchors(cal):
        counts["stock_blocks"]+=1
        eligible=None
        for i in range(a,a+SEARCH):
            counts["signal_dates_checked"]+=1
            history=cal[i-WARMUP+1:i+1]
            if any(d not in lookup for d in history):
                counts["missing_history_dates"]+=1
                continue
            prefix=[lookup[d] for d in history]
            if wave.analyze(prefix)["status"]!="BREAKOUT_CANDIDATE":
                counts["no_fresh_breakout_dates"]+=1
                continue
            p=entry.analyze(prefix)
            if p["status"]!="BREAKOUT_WATCH" or p.get("trend")!="BULLISH_ALIGNMENT" or p["volume_evidence"]["status"]!="VOLUME_CONFIRMED_BREAKOUT_CANDIDATE":
                counts["breakout_filter_rejected_dates"]+=1
                continue
            eligible=(i,history,p)
            break
        if eligible is None:
            counts["blocks_without_entry_signal"]+=1
            continue
        i,history,p=eligible
        counts["selected_signals"]+=1
        end=cal[i+COMMON]
        dates=cal[i+1:i+COMMON+1]
        rows=[lookup[d] for d in history+dates if d in lookup]
        result=matched.compare(cal,rows,signal_date=cal[i],end_date=end,
            initial_stop=p["structural_stop"],
            entry_cap=min(D(p["reward_risk_entry_cap"]),D(p["breakout_chase_cap"])),
            target=p["lower_theoretical_target"],**COSTS)
        result["anchor_date"]=cal[a]
        result["observed_action_in_signal_history"]=any(d in events for d in history)
        result["observed_action_in_common_outcome_path"]=any(d in events for d in dates)
        counts[result["status"]]+=1
        found.append(result)
    return counts,found

def run(root,supplement,key):
    root=Path(root).absolute()
    if any(_is_reparse(p) or not p.is_dir() or (p/".git").exists() for p in (root,*root.parents)):
        raise ValueError("PRIVATE_ROOT")
    cal=list(load_frozen_calendar(root,supplement))
    event_ids,_=frozen_events(root,cal)
    events=defaultdict(set)
    for m,s,d,k in event_ids:
        events[m,s].add(d)
    counts=Counter()
    records=[]
    active=None
    lookup={}
    def finish():
        if active is None:
            return
        c,found=scan(cal,lookup,events[active])
        counts.update(c)
        counts["snapshot_stock_series"]+=1
        records.extend(found)
    def receive(row):
        nonlocal active,lookup
        ident=tuple(row[:2])
        if ident!=active:
            finish()
            active=ident
            lookup={}
        if row[2] in lookup:
            raise ValueError("DUPLICATE_BAR")
        lookup[row[2]]=bar(row)
    footer=verify(root/NAME,key,cal,BASELINE,on_row=receive)
    if footer["rows_sha256"]!=SNAPSHOT_HASH:
        raise ValueError("PINNED_PRICE")
    finish()
    if counts["selected_signals"]!=len(records) or counts["stock_blocks"]!=counts["selected_signals"]+counts["blocks_without_entry_signal"]:
        raise ValueError("CANDIDATE_CONSERVATION")
    clean=[r for r in records if not r["observed_action_in_signal_history"] and not r["observed_action_in_common_outcome_path"]]
    no_outcome_events=[r for r in records if not r["observed_action_in_common_outcome_path"]]
    windows=[]
    for a in anchors(cal):
        subset=[r for r in records if r["anchor_date"]==cal[a]]
        windows.append({"anchor":cal[a],"last_search_date":cal[a+SEARCH-1],
                        "latest_common_end":cal[a+SEARCH-1+COMMON],"summary":matched.summarize(subset)})
    return {"status":"V104_PRICE_VOLUME_PILOT_COMPLETE","snapshot_sha256":SNAPSHOT_HASH,
            "observed_event_sha256":FINAL_HASH,"calendar_sessions":len(cal),
            "window_count":len(windows),"warmup_sessions":WARMUP,"search_sessions":SEARCH,
            "common_outcome_sessions":COMMON,"cost_scenario":COSTS,"counts":dict(counts),
            "all_raw_paths":matched.summarize(records),"no_observed_outcome_action_subset":matched.summarize(no_outcome_events),
            "no_observed_history_or_outcome_action_subset":matched.summarize(clean),
            "windows":windows,"action_subsets_are_retrospective_not_entry_filters":True,
            "no_observed_action_not_proof_of_no_action":True,"corporate_actions_verified":False,
            "raw_price_not_total_return":True,"volume_units_independently_verified":False,
            "historical_roster_verified":False,"survivorship_bias_present":True,
            "historical_availability_verified":False,"fillability_assumed_for_every_present_bar":True,
            "tick_size_limit_lock_and_liquidity_not_modeled":True,
            "full_v102_v103_integration":False,"historical_years_previously_examined":True,
            "no_model_or_policy_selected":True,"true_prospective_holdout":False,
            "portfolio_performance":False,"model_fit_runs":0,"approved_training_rows":0,
            "approved_total_return_rows":0,"actual_predictions_issued":0,"model_release":"BLOCKED",
            "trade_authorized":False,"http_requests":0,"production_neon_writes":0,"line_messages_sent":0}

def main():
    from scripts.twse_archive_key_vault import load_archive_key_hex
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--root",type=Path,required=True)
    p.add_argument("--calendar-supplement",type=Path,required=True)
    p.add_argument("--vault",type=Path,required=True)
    p.add_argument("--output",type=Path,required=True)
    a=p.parse_args()
    if a.output.absolute().parent!=a.root.absolute() or a.output.suffix!=".json" or a.output.exists():
        raise ValueError("OUTPUT_SCOPE")
    key=load_archive_key_hex(a.vault)
    try:
        report=run(a.root,a.calendar_supplement,key)
    finally:
        del key
    with a.output.open("x",encoding="utf-8") as f:
        json.dump(report,f,indent=2,allow_nan=False)
    print(json.dumps({k:v for k,v in report.items() if k!="windows"},indent=2,allow_nan=False))
    print(str(a.output))

if __name__=="__main__":
    main()
