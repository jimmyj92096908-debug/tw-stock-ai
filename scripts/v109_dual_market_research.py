"""Offline dual-market index and breadth research; no training admission."""
import argparse
from collections import Counter
from decimal import Decimal as D
import json
from pathlib import Path
from scripts import v109_tpex_index_history as d

c=d.c
b=c.b
p=d.p
require=p.require
PARENT_SHA="bdffe3ab155907f4edd6303e91a6e0ad69da63fe5c2c8daa7be8948c6afd3820"
WINDOWS=(20,60,120)
SCHEMA=["日期","開市","最高","最低","收市","漲/跌"]

def gate(path):
    raw=p.read_bounded(path,c.MAX)
    require(p.sha(raw)==PARENT_SHA,"V109D_PARENT_SHA")
    r=d.decode(raw)
    require(r["status"]=="V109D_HISTORY_COMPLETE" and r["parent_report_sha256"]==d.PARENT_SHA
        and r["calendar_sha256"]==b.a.e.d.a.h.g.f.EXPECTED_HASH
        and r["planned_months"]==r["saved_months"]==r["matched_months"]==61
        and r["previous_saved_months"]==49 and r["new_saved_months"]==r["http_request_attempts"]==12
        and r["remaining_months"]==0 and r["reference_sessions"]==r["matched_reference_sessions"]==1216
        and r["cache_bytes"]==104314 and r["stop_reason"] is None
        and r["status_counts"]=={"REFERENCE_MATCHED":61}
        and r["source"]==d.URL and r["approved_training_rows"]==r["approved_total_return_rows"]==r["model_fit_runs"]==0
        and r["production_neon_writes"]==r["line_messages_sent"]==0 and r["trade_authorized"] is False
        and r["model_release"]=="BLOCKED","PARENT_GATE")
    return r

def replay(store,cal,parent):
    def no_network(*args):
        raise AssertionError("NETWORK_FORBIDDEN")
    x=d.batch(store,cal,0,fetcher=no_network,pause=no_network)
    require(x["status"]=="V109D_HISTORY_COMPLETE" and x["http_request_attempts"]==x["new_saved_months"]==0
        and x["previous_saved_months"]==61,"REPLAY_STATUS")
    for k in ("saved_months","matched_months","remaining_months","matched_reference_sessions","cache_bytes","status_counts","profiles","closes"):
        require(x[k]==parent[k],"REPLAY_PARITY_"+k.upper())
    require(all(z["fields"]==SCHEMA and z["close_field"]=="收市" for z in x["profiles"].values()),"OBSERVED_SCHEMA")
    require(sorted(x["closes"])==list(cal),"CLOSE_DATE_PARITY")
    return {day:c.numeric(value) for day,value in x["closes"].items()}

def price_metrics(history):
    require(bool(history) and all(isinstance(x,D) and x.is_finite() and x>0 for x in history),"INDEX_VALUE")
    close=history[-1];windows={}
    for w in WINDOWS:
        if len(history)<w+1:
            windows[str(w)]=None;continue
        ma=sum(history[-w:])/w
        windows[str(w)]={"ma":format(ma,"f"),"above_ma":close>ma,"below_ma":close<ma,
            "return_percent":round(float(100*(close/history[-w-1]-1)),6)}
    return {"close":format(close,"f"),"windows":windows,"turnover_twd":None,"turnover_ratio_prior20":None}

def relative(tw,tp):
    require(len(tw)==len(tp) and bool(tw),"RELATIVE_HISTORY")
    out={}
    for w in WINDOWS:
        if len(tw)<w+1:
            out[str(w)]=None;continue
        # Ratio of growth factors, not raw index point difference.
        ratio=(tp[-1]/tp[-w-1])/(tw[-1]/tw[-w-1])
        out[str(w)]={"otc_relative_return_percent":round(float(100*(ratio-1)),6),
            "leader":"OTC" if ratio>1 else "TAIEX" if ratio<1 else "TIE"}
    return out

def joint(a,z):
    if "INSUFFICIENT" in (a,z):return "INSUFFICIENT"
    if a==z=="ALIGNED_STRENGTH":return "BOTH_ALIGNED_STRENGTH"
    if a==z=="ALIGNED_WEAKNESS":return "BOTH_ALIGNED_WEAKNESS"
    if a=="ALIGNED_STRENGTH" and z=="ALIGNED_WEAKNESS":return "TWSE_STRENGTH_TPEX_WEAKNESS"
    if z=="ALIGNED_STRENGTH" and a=="ALIGNED_WEAKNESS":return "TPEX_STRENGTH_TWSE_WEAKNESS"
    return "OTHER_MIXED"

def integrate(cal,tw_rows,otc,breadth_rows):
    require(list(cal)==sorted(set(cal)) and bool(cal),"CALENDAR")
    require([x["date"] for x in tw_rows]==[x["date"] for x in breadth_rows]==list(cal)
        and sorted(otc)==list(cal) and all(x["market"]=="twse" for x in tw_rows)
        and all(x["market"]=="tpex" for x in breadth_rows),"SESSION_PARITY")
    tw=[];tp=[];result=[]
    for day,t,z in zip(cal,tw_rows,breadth_rows):
        require(t["index_code"]=="TAIEX" and t["index_basis"]=="price_return"
            and t["model_admitted"] is False,"TWSE_SCOPE")
        tw.append(c.numeric(t["index_metrics"]["close"]));tp.append(otc[day])
        metrics=price_metrics(tp);s=c.state(metrics)
        # Validate the shared price-only arithmetic independently of turnover.
        tw_metrics=price_metrics(tw)
        require(tw_metrics["windows"]==t["index_metrics"]["windows"] and c.state(tw_metrics)==t["index_state"],"TAIEX_METRIC_PARITY")
        variants={}
        for v in b.VARIANTS:
            breadth=z["variants"][v]["state"]
            require(breadth in ("INSUFFICIENT","BROAD_STRENGTH","BROAD_WEAKNESS","MIXED")
                and z["variants"][v]["model_admitted"] is False,"BREADTH_SCOPE")
            a=t["variants"][v]["comparison"];q=c.compare(s,breadth)
            require(a==c.compare(t["index_state"],t["variants"][v]["breadth_state"]),"TWSE_COMPARISON")
            variants[v]={"twse_breadth_state":t["variants"][v]["breadth_state"],"tpex_breadth_state":breadth,
                "twse_comparison":a,"tpex_comparison":q,"joint_state":joint(a,q)}
        result.append({"date":day,"taiex_metrics":t["index_metrics"],"otc_metrics":metrics,
            "taiex_state":t["index_state"],"otc_state":s,"relative":relative(tw,tp),"variants":variants,
            "historical_available_at":None,"model_admitted":False})
    return result

def run(root,parent,taiex,breadth,supplement):
    root,parent,taiex,breadth,supplement=map(lambda x:Path(x).absolute(),(root,parent,taiex,breadth,supplement))
    require(root==parent.parent==taiex.parent==breadth.parent==supplement.parent and not any(
        p._is_reparse(x) or not x.is_dir() or (x/".git").exists() for x in (root,supplement,*root.parents)),"PRIVATE_SCOPE")
    r=gate(parent);t=d.gate(taiex);z=c.gate(breadth)
    cal,src=b.a.e.d.a.h.g.f.resolve_calendar(root,supplement)
    require(len(cal)==1216 and [(x["market"],x["date"]) for x in z["rows"]]==[(m,day) for m in b.MARKETS for day in cal],"CALENDAR_PARITY")
    require(c.run(root,breadth,supplement)==t,"TAIEX_FULL_REPLAY_PARITY")
    store=root/d.STORE
    require(not (root/(d.STORE+".lock")).exists(),"ACTIVE_CACHE_WRITER")
    otc=replay(store,cal,r)
    rows=integrate(cal,t["rows"],otc,[x for x in z["rows"] if x["market"]=="tpex"])
    return {"status":"V109E_DUAL_MARKET_RESEARCH_COMPLETE","parent_report_sha256":PARENT_SHA,
        "taiex_report_sha256":d.PARENT_SHA,"breadth_report_sha256":c.PARENT_SHA,"calendar_sha256":r["calendar_sha256"],
        "calendar_supplement_directory":src,"reference_sessions":len(cal),"dual_market_sessions":len(rows),
        "index_market_session_rows":2*len(rows),"tpex_receipts_replayed":61,"taiex_receipts_replayed":62,
        "otc_state_counts":dict(Counter(x["otc_state"] for x in rows)),
        "comparison_counts":{v:dict(Counter(x["variants"][v]["tpex_comparison"] for x in rows)) for v in b.VARIANTS},
        "joint_state_counts":{v:dict(Counter(x["variants"][v]["joint_state"] for x in rows)) for v in b.VARIANTS},
        "relative_leader_counts":{str(w):dict(Counter(x["relative"][str(w)]["leader"] if x["relative"][str(w)] else "INSUFFICIENT" for x in rows)) for w in WINDOWS},
        "relative_basis":"OTC price growth factor divided by TAIEX price growth factor minus one",
        "otc_turnover_unknown":True,"price_index_not_total_return":True,"action_mask_not_point_in_time":True,
        "independent_index_crosscheck":False,"historical_availability_verified":False,"historical_roster_verified":False,
        "corporate_actions_verified":False,"thresholds_not_optimized":True,"approved_training_rows":0,
        "approved_total_return_rows":0,"model_fit_runs":0,"http_requests":0,"production_neon_writes":0,
        "line_messages_sent":0,"trade_authorized":False,"model_release":"BLOCKED","rows":rows}

def main():
    ap=argparse.ArgumentParser(description=__doc__)
    for n in ("root","parent","taiex","breadth","supplement","output"):ap.add_argument("--"+n,type=Path,required=True)
    x=ap.parse_args()
    require(x.output.absolute().parent==x.root.absolute() and x.output.suffix==".json"
        and not x.output.exists() and not x.output.is_symlink(),"OUTPUT_SCOPE")
    r=run(x.root,x.parent,x.taiex,x.breadth,x.supplement)
    p.write_json(x.output,r)
    print(json.dumps({**r,"rows":r["rows"][-1:]},ensure_ascii=False,indent=2,allow_nan=False));print(x.output)
if __name__=="__main__":main()
