"""V111H: uncapped holding lifecycle on the exact V111G retrospective signals."""
import argparse
from collections import Counter
from decimal import Decimal
import json
import math
from pathlib import Path
from scripts import v111_daily_breakout_coverage as g

f=g.f;c=g.c;d=g.d;e=g.e;p=g.p;require=g.require
PARENT_SHA="8a2c5b5231430bd1e80bd2dfae4486799fc45ac226a2bcc8b10bead5e7128629"
POLICIES={"structural_dynamic":"fixed_stop","atr3_dynamic":"atr3","confirmed_swing_dynamic":"swing_low"}
BASE_ARMS={"structural_dynamic":"structural_stop20","atr3_dynamic":"atr3_20"}

def net(gross):
    value=float(c.net(float(gross),f.COST))
    require(math.isfinite(value),"NET_FINITE")
    return value

def lifecycle(cal,i,lookup,setup,record):
    require(record["status"] in ("OPEN_REJECTED","ASSUMED_ENTRY_COMPLETE"),"PINNED_ENTRY_SCOPE")
    if record["status"]=="OPEN_REJECTED":
        require(all(v==0 for v in record["net"].values()),"REJECTION_PARITY")
        return {name:{"status":"NO_ENTRY","entry_date":None,"exit_date":None,
            "holding_sessions":0,"observed_sessions":0,"realized_net":None,
            "mark_to_market_gross":None,"day20_comparison_net":0.} for name in POLICIES}
    future=cal[i+1:]
    require(len(future)>=f.H,"OBSERVATION_WINDOW")
    # A missing or zero-volume day stops the known path; do not bridge it.
    # An exit strictly before the gap remains a known hypothetical exit.
    rows=setup["history"]+[lookup[day] for day in future
        if day in lookup and lookup[day]["volume"]>0]
    out={}
    for name,policy in POLICIES.items():
        z=f.trail.simulate(cal,rows,signal_date=cal[i],end_date=cal[-1],
            initial_stop=setup["stop"],entry_cap=setup["cap"],policy=policy)
        status=z["status"]
        require(status in ("EXITED_SCENARIO","OPEN_CENSORED","UNKNOWN_MISSING_SESSION"),"DYNAMIC_SCOPE")
        require(z["entry_date"]==future[0],"ENTRY_PARITY")
        sessions=z["sessions"]
        n=len(sessions)
        require(n>0 and [r["date"] for r in sessions]==future[:n],"PATH_CONTINUITY")
        realized=net(Decimal(z["gross_price_return"])) if status=="EXITED_SCENARIO" else None
        mark=float(Decimal(z["unrealized_gross_price_return"])) if status=="OPEN_CENSORED" else None
        # Reconstruct the forced-day-20 comparison from the same trajectory.
        # The longer path may not change any earlier stop or close observation.
        if status=="EXITED_SCENARIO" and n<=f.H:
            day20=realized
        else:
            require(n>=f.H,"DAY20_PATH")
            day20=net(Decimal(lookup[future[f.H-1]]["close"])/Decimal(z["entry_price"])-1)
        if name in BASE_ARMS:
            require(abs(day20-record["net"][BASE_ARMS[name]])<=1e-10,"DAY20_REPLAY")
        out[name]={"status":status,"entry_date":z["entry_date"],"entry_price":z["entry_price"],
            "exit_date":z["exit_date"],"exit_price":z["exit_price"],
            "exit_reason":z.get("exit_reason"),"holding_sessions":n if realized is not None else None,
            "observed_sessions":n,"last_observed_date":sessions[-1]["date"],
            "unknown_date":z.get("unknown_date"),"next_stop":z.get("next_stop"),
            "realized_net":realized,"mark_to_market_gross":mark,"day20_comparison_net":day20,
            "held_beyond_day20":n>f.H}
    return out

def signal_summary(values):
    # These are signal-path observations, not distinct independent dates.
    z=e.daily_summary(values)
    return {k.replace("dates","signals").replace("leave_one_date_out","leave_one_signal_out"):v
        for k,v in z.items()}

def marked_net(path):
    if path["status"]=="EXITED_SCENARIO":return path["realized_net"]
    if path["status"]=="OPEN_CENSORED":return net(path["mark_to_market_gross"])
    return None

def common_mark_comparison(rows):
    entries=[r for r in rows if r["entry_status"]=="ASSUMED_ENTRY_COMPLETE"]
    common=[r for r in entries if all(marked_net(r["policies"][k]) is not None for k in POLICIES)]
    return {"entered_signals":len(entries),"common_observed_signals":len(common),
        "excluded_unknown_signals":len(entries)-len(common),
        "hold20_net":signal_summary([r["baseline_net"]["hold20"] for r in common]),
        "dynamic_net_with_hypothetical_cutoff_liquidation":{k:signal_summary([
            marked_net(r["policies"][k]) for r in common]) for k in POLICIES},
        "paired_delta_vs_hold20":{k:signal_summary([
            marked_net(r["policies"][k])-r["baseline_net"]["hold20"] for r in common]) for k in POLICIES},
        "open_marks_are_not_realized":True,"different_holding_lengths":True}

def describe(rows):
    out={}
    for name in POLICIES:
        paths=[r["policies"][name] for r in rows]
        exits=[r for r in paths if r["status"]=="EXITED_SCENARIO"]
        marks=[r for r in paths if r["status"]=="OPEN_CENSORED"]
        counts=Counter(r["status"] for r in paths)
        require(sum(counts.values())==len(rows),"PATH_COUNTS")
        out[name]={"status_counts":dict(counts),"signals":len(paths),
            "realized_exit_count":len(exits),"open_at_cutoff_count":len(marks),
            "unknown_path_count":counts["UNKNOWN_MISSING_SESSION"],
            "held_beyond_20_observed":sum(r.get("held_beyond_day20",False) for r in paths),
            "exited_holding_sessions":signal_summary([r["holding_sessions"] for r in exits]),
            "exited_only_net":signal_summary([r["realized_net"] for r in exits]),
            "open_only_unrealized_gross":signal_summary([r["mark_to_market_gross"] for r in marks]),
            "exit_only_delta_vs_same_signal_hold20":signal_summary([
                r["policies"][name]["realized_net"]-r["baseline_net"]["hold20"]
                for r in rows if r["policies"][name]["status"]=="EXITED_SCENARIO"]),
            "exit_only_delta_vs_day20_same_policy":signal_summary([
                r["realized_net"]-r["day20_comparison_net"] for r in exits])}
    return out

def run(root,supplement,key,dual,baseline,prior_f,prior_g):
    parent=c.b.a.pinned(prior_g,PARENT_SHA,16*1024*1024)
    require(parent["status"]=="V111G_DAILY_BREAKOUT_COVERAGE_RESEARCH_COMPLETE"
        and parent["parent_sha256"]==g.PARENT_SHA and parent["baseline_sha256"]==d.PARENT_SHA
        and parent["matched_matrix_sha256"]==d.MATRIX_SHA and parent["research_rows"]==c.TOTAL
        and parent["daily_market_windows"]==798 and parent["screened_feature_rows"]==522085
        and parent["screen_counts"]=={"NO_FRESH_BREAKOUT":517232,"FILTER_REJECTED":4757,"BREAKOUT":96}
        and parent["model_release"]=="BLOCKED" and parent["trade_authorized"] is False
        and parent["model_selected"] is False and parent["approved_training_rows"]==0,
        "PARENT_GATE")
    records=[]
    def capture(cal,i,m,s,lookup,setup,record):
        require(s not in ("1589","1808"),"EXCLUDED_STOCK")
        records.append({"date":cal[i],"market":m,"stock_id":s,"score":record["score"],
            "entry_status":record["status"],"baseline_net":dict(record["net"]),
            "policies":lifecycle(cal,i,lookup,setup,record)})
    replay=g.run(root,supplement,key,dual,baseline,prior_f,on_candidate=capture)
    require(replay==parent,"V111G_EXACT_REPLAY")
    records.sort(key=lambda r:(r["date"],r["market"],r["stock_id"]))
    require(len(records)==len({(r["date"],r["market"],r["stock_id"]) for r in records})==96
        and Counter(r["entry_status"] for r in records)=={"ASSUMED_ENTRY_COMPLETE":65,"OPEN_REJECTED":31},
        "ENTRY_COUNTS")
    results=[]
    for year,expected in (("2025",55),("2026",41)):
        rows=[r for r in records if r["date"].startswith(year)]
        require(len(rows)==expected,"YEAR_COUNTS")
        results.append({"year":year,"signals":len(rows),"entry_status_counts":dict(Counter(r["entry_status"] for r in rows)),
            "policies":describe(rows),"common_mark_comparison":common_mark_comparison(rows)})
    return {"status":"V111H_DYNAMIC_HOLDING_RESEARCH_COMPLETE","parent_sha256":PARENT_SHA,
        "baseline_sha256":d.PARENT_SHA,"matched_matrix_sha256":d.MATRIX_SHA,"research_rows":c.TOTAL,
        "replayed_market_windows":798,"replayed_screened_rows":522085,"signals":96,
        "assumed_entries":65,"rejected_entries":31,"policies":list(POLICIES),
        "observation_cutoff":"2026-11-27","no_fixed_exit_deadline":True,
        "day20_control_preserved":True,"original_entry_rules_preserved":True,
        "open_positions_not_realized":True,"missing_outcomes_imputed":False,
        "exit_only_statistics_condition_on_exit":True,"signal_paths_not_portfolio":True,
        "overlapping_horizons":True,"historical_availability_verified":False,
        "historical_roster_verified":False,"corporate_actions_verified":False,
        "fillability_assumed_not_verified":True,"raw_price_labels_only":True,
        "survivorship_bias_present":True,"true_prospective_holdout":False,
        "model_selected":False,"results":results,"records":records,
        **{k:0 for k in c.b.a.n.ZERO_FIELDS},"model_fit_runs":2,
        "model_artifacts_persisted":0,"actual_predictions_issued":0,"trade_authorized":False,"model_release":"BLOCKED"}

def main():
    ap=argparse.ArgumentParser(description=__doc__)
    for k in ("root","calendar-supplement","vault","dual","baseline","prior-f","prior-g","output"):
        ap.add_argument("--"+k,type=Path,required=True)
    x=ap.parse_args();root=x.root.absolute();out=x.output.absolute()
    require(all(q.absolute().parent==root for q in (x.calendar_supplement,x.dual,x.baseline,x.prior_f,x.prior_g,out))
        and not any(p._is_reparse(q) or not q.is_dir() or (q/".git").exists() for q in (root,*root.parents))
        and out.suffix==".json" and not out.exists() and not out.is_symlink(),"PRIVATE_SCOPE")
    from scripts.twse_archive_key_vault import load_archive_key_hex
    key=load_archive_key_hex(x.vault)
    try:r=run(root,x.calendar_supplement.absolute(),key,x.dual.absolute(),x.baseline.absolute(),
        x.prior_f.absolute(),x.prior_g.absolute())
    finally:del key
    p.write_json(out,r)
    print(json.dumps({k:v for k,v in r.items() if k!="records"},ensure_ascii=False,indent=2,allow_nan=False))
    print(out)

if __name__=="__main__":main()
