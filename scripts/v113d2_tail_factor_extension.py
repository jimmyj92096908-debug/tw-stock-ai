"""V113D.2: isolated tail-only lag1 Base15 feature extension.

Replay pinned baseline; build a fresh 20-session institutional state from
the original verified cache, append the ten pinned new responses and join
only the five previously empty signal dates. No labels used for new rows.
"""
import argparse
from collections import defaultdict,Counter
from datetime import datetime
import hashlib
import json
from pathlib import Path
import numpy as np
from scripts import v113d1_tail_institutional_retrieval as t
from scripts import v51_institutional_cache_replay as cache
from scripts.v51_institutional_daily_windows import Windows
from scripts.v51_daily_chip_research import normalize

d=t.d;v=d.v;j=t.j;require=t.require
CAPTURE_SHA="70e727784492727769f3cfb91541a9ea8996f036d246ec9a082415d185ff7b63"
COUNTS=(1087,808,1092,800,1082,804,1092,781,1092,773)
MARKETS=("twse","tpex")
SIGNALS=("2026-11-23","2026-11-24","2026-11-25","2026-11-26","2026-11-27")

def load_capture(root,folder):
    require(folder.parent==root and folder.is_dir() and not d.p._is_reparse(folder)
        and folder.name.startswith("v113d1-tail-institutional-"),"CAPTURE_SCOPE")
    report=v.c.b.a.pinned(folder/"report.json",CAPTURE_SHA,4*1024*1024)
    require(report["status"]=="V113D1_TAIL_CAPTURE_COMPLETE" and report["parent_sha256"]==t.PARENT_SHA
        and report["verified_market_days"]==report["http_request_attempts"]==report["planned_requests"]==10
        and report["automatic_retries"]==0 and report["arithmetic_rows_by_market"]=={"twse":5445,"tpex":3966}
        and report["original_cache_not_written"] is True and report["historical_publication_time_verified"] is False
        and report["incremental_factors_recomputed"] is False and report["model_release"]=="BLOCKED"
        and report["trade_authorized"] is False and report["actual_predictions_issued"]==0,"CAPTURE_REPORT")
    require(len(report["entries"])==10,"CAPTURE_COUNT")
    template=t.r.tpex_template(root);result={m:{} for m in MARKETS}
    for entry,(m,day),count in zip(report["entries"],t.PLAN,COUNTS,strict=True):
        stem=f"{m}-{day}"
        _,_,receipt=cache.read(folder/(stem+".receipt.json"),root)
        sha,raw,body=cache.read(folder/(stem+".response.json"),root)
        require(receipt=={k:x for k,x in entry.items() if k not in ("status","counts")}
            and entry["status"]=="arithmetic_match" and receipt["market"]==m and receipt["date"]==day
            and receipt["source"]==t.r.URLS[m] and receipt["params"]==t.r.parameters(m,day,template)
            and receipt["research_only"] is True and receipt["response_sha256"]==sha,"CAPTURE_BINDING")
        stamp=datetime.fromisoformat(receipt["captured_at_utc"])
        require(stamp.utcoffset() is not None and stamp.utcoffset().total_seconds()==0
            and stamp.date().isoformat()>day,"CAPTURE_TIME")
        counts=t.r.inspect(raw,m,day)
        require(counts==entry["counts"] and counts["ARITHMETIC_MATCH"]==count,"CAPTURE_ARITHMETIC")
        result[m][day]=body
    return result

def window_vector(cohort,m,s,day,sums):
    if s in ("1589","1808") or (m,s) not in cohort.bars:return None
    value=normalize(cohort.bars[m,s],cohort.index[day],sums)
    if value is None:return None
    require(len(value)==3 and np.isfinite(value).all(),"NORMALIZED_VECTOR")
    return tuple(value)

def assemble(cal,technical,normalized):
    require(tuple(cal[-6:-1])==t.DATES and tuple(cal[-5:])==SIGNALS,"SIGNAL_SCOPE")
    allowed={(m,day) for m in MARKETS for day in SIGNALS}
    require(set(technical)<=allowed and set(normalized)<={
        (m,day) for m in MARKETS for day in t.DATES},"GROUP_SCOPE")
    groups=[]
    for day,source in zip(SIGNALS,t.DATES,strict=True):
        for m in MARKETS:
            tech=technical.get((m,day),{})
            chips=normalized.get((m,source),{})
            rows=[]
            for sid in sorted(set(tech)&set(chips)):
                require(isinstance(sid,str) and len(sid)==4 and sid.isascii() and sid.isdigit()
                    and sid not in ("1589","1808"),"STOCK_SCOPE")
                x=np.asarray(tech[sid],dtype=float);y=np.asarray(chips[sid],dtype=float)
                require(x.shape==(12,) and y.shape==(3,) and np.isfinite(x).all() and np.isfinite(y).all(),"FEATURE_VECTOR")
                rows.append({"stock_id":sid,"features":[*x.tolist(),*y.tolist()]})
            groups.append({"market":m,"date":day,"chip_source_date":source,
                "technical_rows":len(tech),"normalized_prior_chip_rows":len(chips),
                "joined_feature_rows":len(rows),"feature_sha256":d.a.digest(rows),
                "rows":rows})
    return groups

def run(root,supplement,key,parent_path,capture_path):
    parent=v.c.b.a.pinned(parent_path,t.PARENT_SHA,4*1024*1024)
    cal=list(d.c.load_frozen_calendar(root,supplement))
    t.validate_parent(parent,cal)
    extra=load_capture(root,capture_path)
    # The first 20 sessions end on the last baseline institutional date.
    prior=cal[-26:-6]
    require(len(prior)==20 and prior[-1]=="2026-11-19","WARMUP_SCOPE")
    available=t.date_sets(root,cal)
    require(set(prior)<=available and not set(t.DATES)&available,"WARMUP_CACHE_SCOPE")
    cohort=j.Cohorts(cal)
    footer=j.verify(root/j.NAME,key,cal,j.BASELINE,on_row=cohort.price)
    require(footer["rows_sha256"]==j.SNAPSHOT_HASH,"PINNED_PRICE")
    baseline=j.Join(cohort)
    normalized=defaultdict(dict)
    def on_window(m,s,day,sums):
        z=window_vector(cohort,m,s,day,sums)
        if z is not None:
            target=normalized[m,day]
            require(s not in target,"DUPLICATE_NORMALIZED")
            target[s]=z
    tail=Windows(cal,on_window=on_window)
    prior_set=set(prior)
    def replayer(root,calendar,*,on_bound):
        def receive(m,day,obj):
            on_bound(m,day,obj)
            if day in prior_set:tail.consume(m,day,obj)
        return cache.run(root,calendar,on_bound=receive)
    old=j.repairs(root)
    proof=j.merge(root,cal,old,replayer=replayer,on_window=baseline.window)
    j.verify_expanded(proof)
    for m,pin in j.PINS.items():
        require(baseline.windows[m]["window_rows"]==pin[2] and tail.days[m]==prior_set,"WINDOW_CALLBACK_DRIFT")
        i=cohort.index[prior[-1]]
        expected={s:tuple(z[i]) for (market,s),z in baseline.chips.items()
            if market==m and np.isfinite(z[i]).all()}
        require(expected==normalized[m,prior[-1]],"WARMUP_NORMALIZATION_PARITY")
        del normalized[m,prior[-1]]
        for day in t.DATES:tail.consume(m,day,extra[m][day])
        require(tail.days[m]==prior_set|set(t.DATES),"TAIL_DAY_CONSERVATION")
    tail.report()
    technical=defaultdict(dict)
    def pair(raw,adj):
        baseline.pair(raw,adj)
        m,s,day=adj[:3]
        if day in SIGNALS:
            z=np.asarray(adj[3],dtype=float)
            require(raw[:3]==adj[:3] and s not in technical[m,day] and z.shape==(12,)
                and np.isfinite(z).all(),"TECHNICAL_SCOPE")
            technical[m,day][s]=z.tolist()
    proof=j.reference_run(root,cal,key,on_pair=pair)
    require(dict(baseline.paired)==j.PAIR_COUNTS and proof["paired_raw_vector_sha256"]==j.RAW_HASH
        and proof["reference_scenario_vector_sha256"]==j.ADJ_HASH
        and proof["applied_reference_sha256"]==j.TRANSITION_HASH,"PINNED_TECHNICAL")
    lag=next(z for z in baseline.report()["scenarios"] if z["lag_reference_sessions"]==1)
    require(lag["joined_rows"]==d.c.TOTAL and lag["keyed_feature_sha256"]==d.c.FEATURE_SHA
        and all(not set(SIGNALS)&baseline.dates[m,1] for m in MARKETS),"BASELINE_PIN")
    groups=assemble(cal,technical,normalized)
    original={(z["market"],z["date"]):z for z in parent["tail_rows"]}
    for g in groups:
        old=original[g["market"],g["date"]]
        require(old["joined_feature_rows"]==0 and old["technical_rows"]==g["technical_rows"]
            and g["joined_feature_rows"]>=10,"TAIL_GROUP_PARITY")
    total=sum(g["joined_feature_rows"] for g in groups)
    return {"status":"V113D2_TAIL_FEATURE_EXTENSION_COMPLETE","capture_sha256":CAPTURE_SHA,
        "parent_sha256":t.PARENT_SHA,"baseline_feature_sha256":d.c.FEATURE_SHA,
        "baseline_research_rows":d.c.TOTAL,"baseline_unchanged":True,
        "latest_common_feature_date":SIGNALS[-1],"added_feature_rows":total,
        "combined_research_rows":d.c.TOTAL+total,"new_signal_dates":list(SIGNALS),
        "new_group_count":len(groups),"groups":groups,"feature_names":list(d.c.NAMES),
        "warmup_normalization_parity":True,"label_filter_used_for_new_rows":False,
        "historical_publication_time_verified":False,"eligible_roster_verified":False,
        "research_only":True,"model_fit_runs":0,"actual_predictions_issued":0,
        "approved_training_rows":0,"approved_total_return_rows":0,"http_requests":0,
        "production_neon_writes":0,"line_messages_sent":0,"orders_submitted":0,
        "trade_authorized":False,"model_release":"BLOCKED"}

def main():
    ap=argparse.ArgumentParser(description=__doc__)
    for name in ("root","calendar-supplement","vault","parent","capture","output"):
        ap.add_argument("--"+name,type=Path,required=True)
    x=ap.parse_args();root=x.root.absolute();out=x.output.absolute()
    require(all(q.absolute().parent==root for q in (x.calendar_supplement,x.parent,x.capture,out))
        and not any(d.p._is_reparse(q) or not q.is_dir() or (q/".git").exists() for q in (root,*root.parents))
        and out.suffix==".json" and not out.exists() and not out.is_symlink(),"PRIVATE_SCOPE")
    from scripts.twse_archive_key_vault import load_archive_key_hex
    key=load_archive_key_hex(x.vault)
    try:r=run(root,x.calendar_supplement.absolute(),key,x.parent.absolute(),x.capture.absolute())
    finally:del key
    raw=t.json_bytes(r)
    require(len(raw)<=16*1024*1024,"REPORT_SIZE")
    t.write_once(out,raw)
    print(json.dumps({**r,"groups":[{k:z for k,z in g.items() if k!="rows"} for g in r["groups"]],
        "report_sha256":hashlib.sha256(raw).hexdigest()},ensure_ascii=False,indent=2,allow_nan=False))
    print(out)

if __name__=="__main__":main()
