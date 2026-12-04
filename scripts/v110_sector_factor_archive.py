"""V110F: immutable full-history TWSE sector factor archive, research only."""
import argparse
from collections import Counter
import json
from pathlib import Path
from scripts import v110_sector_history_coverage as e

p=e.p
a=e.a
b=e.b
c=e.c
d=e.d
require=p.require
FINAL_SHA="9c0d3d7bb70d877657e5e423c9706014fcb1d4bc2c984b0d24451298f0851f42"

def gate(path):
    raw=p.read_bounded(path,a.e.c.MAX)
    require(p.sha(raw)==FINAL_SHA,"V110E_FINAL_SHA")
    r=b.decode(raw)
    require(r["status"]=="V110E_COVERAGE_RESEARCH_COMPLETE"
        and r["reference_sessions"]==r["matched_dates"]==r["saved_dates"]==r["contiguous_matched_prefix_sessions"]==1216
        and r["remaining_dates"]==0 and r["missing_dates"]==[] and r["source_review_dates"]==[]
        and r["stop_reason"] is None and r["sector_candidate_rows"]==38580
        and r["ranked_rows"]==33404 and r["ranked_dates"]==1096 and r["rank_change_rows"]==32969
        and r["latest_rank_date"]=="2026-11-27" and len(r["manifest"])==1216
        and r["approved_training_rows"]==r["approved_total_return_rows"]==r["model_fit_runs"]==r["http_requests"]==0
        and r["production_neon_writes"]==r["line_messages_sent"]==0 and r["trade_authorized"] is False
        and r["model_release"]=="BLOCKED","V110E_FINAL_GATE")
    return r

def archive(cal,idx,records,manifest):
    require([m["date"] for m in manifest]==list(cal) and set(records)==set(cal),"FULL_CALENDAR")
    hashes={m["date"]:m["sha256"] for m in manifest}
    require(all(m["status"]==b.GOOD and m["sector_count"]==len(records[m["date"]])
        and isinstance(m["sha256"],str) and len(m["sha256"])==64
        and all(x in "0123456789abcdef" for x in m["sha256"]) for m in manifest),"MANIFEST_SCHEMA")
    rel=c.integrate(cal,idx,records)
    rot=d.integrate(cal,rel)
    require(len(rel)==len(rot)==sum(m["sector_count"] for m in manifest),"ROW_COUNT")
    rows=[];labels=Counter();ranked=Counter();cohorts=Counter()
    for x,y in zip(rel,rot):
        day=x["date"];label=x["sector_label"]
        require((day,label)==(y["date"],y["sector_label"]),"ROW_KEY")
        rows.append({**x,**y,"source_sha256":hashes[day],"market":"twse",
            "historical_sector_membership_verified":False,"historical_available_at":None,"model_admitted":False})
        labels[label]+=1
        if y["equal_weight_rank_score"] is not None:ranked[day]+=1
    cohorts.update(ranked.values())
    return {"rows":rows,"label_session_counts":dict(sorted(labels.items())),
        "ranked_peer_count_date_counts":dict(sorted(cohorts.items())),
        "ranked_rows":sum(ranked.values()),"ranked_dates":len(ranked),
        "latest_rank_date":max(ranked,default=None),
        "rank_change_rows":sum(x["rank_score_change_5_sessions"] is not None for x in rows),
        "state_counts":dict(Counter(x["state"] for x in rows))}

def run(root,parent,pilot,history,supplement,coverage):
    root,parent,pilot,history,supplement,coverage=map(lambda x:Path(x).absolute(),
        (root,parent,pilot,history,supplement,coverage))
    require(coverage.parent==root and not p._is_reparse(coverage),"COVERAGE_SCOPE")
    r=gate(coverage)
    require(e.run(root,parent,pilot,history,supplement)==r,"FULL_REPLAY_PARITY")
    source=a.gate(parent)
    cal,src=a.e.b.a.e.d.a.h.g.f.resolve_calendar(root,supplement)
    require([x["date"] for x in source["rows"]]==list(cal),"CALENDAR_PARITY")
    idx={x["date"]:a.e.c.numeric(x["taiex_metrics"]["close"]) for x in source["rows"]}
    prior=b.gate(pilot,idx);store=root/b.STORE
    lock=root/(b.STORE+".lock")
    with lock.open("xb") as f:f.write(b"V110F read lock\n")
    try:
        scan=b.batch(store,cal,idx,prior,0)
        require(scan["status"]=="V110B_HISTORY_COMPLETE" and scan["manifest"]==r["manifest"]
            and scan["cache_bytes"]==r["cache_bytes"] and scan["http_request_attempts"]==0,"MANIFEST_PARITY")
        records={}
        for m in scan["manifest"]:
            day=m["date"]
            rec,x=prior[day] if day in prior else b.read_job(store/day,day,idx[day])
            require(x["status"]==b.GOOD and rec["sha256"]==m["sha256"]
                and rec["bytes"]==m["bytes"] and x["sector_count"]==m["sector_count"],"RECEIPT_PARITY")
            records[day]={k:a.e.c.numeric(v) for k,v in x["sector_closes"].items()}
        out=archive(cal,idx,records,scan["manifest"])
        require(len(out["rows"])==r["sector_candidate_rows"] and all(out[k]==r[k] for k in
            ("ranked_rows","ranked_dates","latest_rank_date","rank_change_rows","state_counts")),"ARCHIVE_PARITY")
        require(out["label_session_counts"]==scan["sector_label_session_counts"],"LABEL_PARITY")
    finally:lock.unlink()
    return {"status":"V110F_SECTOR_FACTOR_ARCHIVE_RESEARCH_COMPLETE","coverage_report_sha256":FINAL_SHA,
        "calendar_sha256":r["calendar_sha256"],"calendar_supplement_directory":src,
        "reference_sessions":len(cal),"matched_dates":len(records),"sector_candidate_rows":len(out["rows"]),
        **out,"price_index_not_total_return":True,"historical_availability_verified":False,
        "historical_sector_membership_verified":False,"tpex_sector_history_verified":False,
        "peer_overlap_not_certified":True,"approved_training_rows":0,"approved_total_return_rows":0,
        "model_fit_runs":0,"http_requests":0,"production_neon_writes":0,"line_messages_sent":0,
        "trade_authorized":False,"model_release":"BLOCKED"}

def main():
    ap=argparse.ArgumentParser(description=__doc__)
    for n in ("root","parent","pilot","history","supplement","coverage","output"):
        ap.add_argument("--"+n,type=Path,required=True)
    x=ap.parse_args()
    require(x.output.absolute().parent==x.root.absolute() and x.output.suffix==".json"
        and not x.output.exists() and not x.output.is_symlink(),"OUTPUT_SCOPE")
    r=run(x.root,x.parent,x.pilot,x.history,x.supplement,x.coverage)
    p.write_json(x.output,r)
    print(json.dumps({**r,"rows":len(r["rows"])},ensure_ascii=False,indent=2,allow_nan=False))
    print(x.output)
if __name__=="__main__":main()
