"""Offline descriptive breadth regimes; not a trading rule or trained model."""
import argparse
from collections import Counter
import json
from pathlib import Path
from scripts import v109_market_breadth_research as a

p=a.p
require=p.require
PARENT_SHA="4c4f30ece7c17a16c0e511a20f625f24aa10e388da92b44176496ff28ce63fd1"
MAX=24*1024**2
MIN_COUNT=100
MIN_RAW_SHARE=0.8
MIN_MASK_SHARE=0.8
LOOKBACK=5
MARKETS=("twse","tpex")
WINDOWS=("1","20","60","120")
VARIANTS=("raw","no_observed_action")

def gate(path):
    raw=p.read_bounded(path,MAX)
    require(p.sha(raw)==PARENT_SHA,"V109A_PARENT_SHA")
    r=a.e.d.c.decode(raw)
    require(r["status"]=="V109A_RETROSPECTIVE_MARKET_BREADTH_COMPLETE"
        and r["parent_report_sha256"]==a.PARENT_SHA and r["economics_candidate_sha256"]==a.e.PIN
        and r["snapshot_sha256"]==a.e.SNAPSHOT_HASH and r["calendar_sha256"]==a.e.d.a.h.g.f.EXPECTED_HASH
        and r["authenticated_price_rows"]==1778742 and r["snapshot_stock_series"]==1533
        and r["reference_sessions"]==1216 and r["market_session_rows"]==2432
        and r["observed_event_identities"]==8223 and r["windows"]==[1,20,60,120]
        and r["approved_training_rows"]==r["approved_total_return_rows"]==r["model_fit_runs"]==r["http_requests"]==0
        and r["production_neon_writes"]==r["line_messages_sent"]==0 and r["model_release"]=="BLOCKED","PARENT_GATE")
    return r

def count(n):
    require(type(n) is int and n>=0,"COUNT")
    return n

def pct(n,d):
    return round(100*n/d,6) if d else None

def validate(row):
    require(row["market"] in MARKETS,"MARKET")
    n=count(row["observed_bars"])
    require(count(row["positive_volume_bars"])<=n and set(row["windows"])==set(WINDOWS),"ROW_SCOPE")
    for w in WINDOWS:
        pair=row["windows"][w]
        require(set(pair)==set(VARIANTS),"VARIANTS")
        metrics=("advance","decline","unchanged") if w=="1" else ("above_ma","below_ma","at_ma")
        extra=() if w=="1" else ("new_close_high","new_close_low")
        for v in VARIANTS:
            x=pair[v];eligible=count(x["eligible"])
            require(set(x)=={"eligible","percent_"+metrics[0],*metrics,*extra},"FIELDS")
            require(sum(count(x[k]) for k in metrics)==eligible<=n,"COUNT_PARITY")
            require(sum(count(x[k]) for k in extra)<=eligible,"EXTREMA_PARITY")
            require(x["percent_"+metrics[0]]==pct(x[metrics[0]],eligible),"PERCENT_PARITY")
        require(all(pair["no_observed_action"][k]<=pair["raw"][k] for k in ("eligible",*metrics,*extra)),"MASK_SUBSET")
    return row

def features(row,variant):
    out={}
    for w in WINDOWS:
        x=row["windows"][w][variant];raw=row["windows"][w]["raw"]["eligible"];n=x["eligible"]
        raw_coverage=raw/row["observed_bars"] if row["observed_bars"] else 0
        mask_coverage=n/raw if raw else 0
        sufficient=n>=MIN_COUNT and raw_coverage>=MIN_RAW_SHARE and (variant=="raw" or mask_coverage>=MIN_MASK_SHARE)
        k="advance" if w=="1" else "above_ma"
        out[w]={"eligible":n,"raw_sample_share":round(raw_coverage,6),"variant_sample_share":round(mask_coverage,6),
            "sufficient_for_research":sufficient,"positive_percent":pct(x[k],n) if sufficient else None,
            "net_extrema_percent":pct(x["new_close_high"]-x["new_close_low"],n) if sufficient and w!="1" else None}
    return out

def state(f):
    vals=[f[w]["positive_percent"] for w in ("20","60")]
    if None in vals:return "INSUFFICIENT"
    short,medium=vals
    if min(short,medium)>=60:return "BROAD_STRENGTH"
    if max(short,medium)<=40:return "BROAD_WEAKNESS"
    return "MIXED"

def change(now,previous):
    if previous is None:return None
    x=now["20"]["positive_percent"];y=previous["20"]["positive_percent"]
    return None if x is None or y is None else round(x-y,6)

def classify(rows):
    result=[];hist={v:[] for v in VARIANTS};prior={v:None for v in VARIANTS};streak={v:0 for v in VARIANTS}
    for row in rows:
        out={"market":row["market"],"date":row["date"],"variants":{}}
        for v in VARIANTS:
            f=features(row,v);s=state(f);history=hist[v]
            # All intermediate sessions must have sufficient 20-day data.
            previous=history[-LOOKBACK] if len(history)>=LOOKBACK and all(
                z["20"]["positive_percent"] is not None for z in history[-LOOKBACK:]) else None
            delta=change(f,previous)
            direction="UNKNOWN" if delta is None else "IMPROVING" if delta>=5 else "DETERIORATING" if delta<=-5 else "STABLE"
            streak[v]=0 if s=="INSUFFICIENT" else streak[v]+1 if prior[v]==s else 1
            prior[v]=s;history.append(f)
            out["variants"][v]={"features":f,"state":s,"state_streak":streak[v],"ma20_change_5_sessions_pp":delta,
                "direction":direction,"model_admitted":False}
        raw,mask=(out["variants"][v]["state"] for v in VARIANTS)
        out["comparison"]="INSUFFICIENT" if "INSUFFICIENT" in (raw,mask) else "AGREE" if raw==mask else "DISAGREE"
        result.append(out)
    return result

def run(root,parent,supplement):
    root,parent=map(lambda x:Path(x).absolute(),(root,parent))
    require(parent.parent==root and not any(p._is_reparse(x) or not x.is_dir() or (x/".git").exists()
        for x in (root,*root.parents)),"PRIVATE_SCOPE")
    r=gate(parent);cal,src=a.e.d.a.h.g.f.resolve_calendar(root,supplement)
    require(len(cal)==1216 and len(r["rows"])==2432,"ROW_COUNT")
    require([(x["market"],x["date"]) for x in r["rows"]]==[(m,d) for m in MARKETS for d in cal],"SESSION_PARITY")
    for x in r["rows"]:validate(x)
    require(sum(x["observed_bars"] for x in r["rows"])==1778742,"BAR_CONSERVATION")
    output=[];summary={}
    for m in MARKETS:
        rows=classify([x for x in r["rows"] if x["market"]==m]);output.extend(rows)
        summary[m]={"comparison_counts":dict(Counter(x["comparison"] for x in rows)),
            "state_counts":{v:dict(Counter(x["variants"][v]["state"] for x in rows)) for v in VARIANTS},
            "direction_counts":{v:dict(Counter(x["variants"][v]["direction"] for x in rows)) for v in VARIANTS},
            "sufficient_sessions":{v:{w:sum(x["variants"][v]["features"][w]["sufficient_for_research"] for x in rows) for w in WINDOWS} for v in VARIANTS}}
    return {"status":"V109B_BREADTH_REGIME_RESEARCH_COMPLETE","parent_report_sha256":PARENT_SHA,
        "calendar_sha256":r["calendar_sha256"],"snapshot_sha256":r["snapshot_sha256"],
        "calendar_supplement_directory":src,"market_session_rows":len(output),"reference_sessions":len(cal),
        "fixed_research_thresholds":{"minimum_count":MIN_COUNT,"minimum_raw_sample_share":MIN_RAW_SHARE,
        "minimum_mask_sample_share":MIN_MASK_SHARE,"strength_percent":60,"weakness_percent":40,"direction_pp":5,"lookback":LOOKBACK},
        "thresholds_not_optimized":True,"ma20_ma60_define_state_ma120_diagnostic_only":True,
        "sample_share_not_roster_coverage":True,"action_mask_not_point_in_time":True,
        "market_regime_not_official_index_trend":True,"historical_roster_verified":False,
        "corporate_actions_verified":False,"historical_availability_verified":False,"official_index_verified":False,
        "approved_training_rows":0,"approved_total_return_rows":0,"model_fit_runs":0,"http_requests":0,
        "production_neon_writes":0,"line_messages_sent":0,"trade_authorized":False,"model_release":"BLOCKED",
        "summary":summary,"rows":output}

def main():
    ap=argparse.ArgumentParser(description=__doc__)
    for n in ("root","parent","output"):ap.add_argument("--"+n,type=Path,required=True)
    ap.add_argument("--supplement",type=Path);x=ap.parse_args()
    require(x.output.absolute().parent==x.root.absolute() and x.output.suffix==".json"
        and not x.output.exists() and not x.output.is_symlink(),"OUTPUT_SCOPE")
    r=run(x.root,x.parent,x.supplement)
    p.write_json(x.output,r)
    print(json.dumps({**r,"rows":[z for z in r["rows"] if z["date"]==r["rows"][-1]["date"]]},ensure_ascii=False,indent=2,allow_nan=False))
    print(x.output)
if __name__=="__main__":main()
