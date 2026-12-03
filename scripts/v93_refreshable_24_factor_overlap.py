"""Refresh exact 24-factor research overlap from authenticated V88 sources.

No network requests, source mutation, imputation, training or release.
Recompute masks each run; next-session masks are audit-only.
"""
import argparse
from collections import Counter
from datetime import datetime,time
import hashlib
import json
from pathlib import Path
from scripts import v92_overlap_priority_backfill as priority
from scripts import v91_exact_24_factor_overlap as base
from scripts import v90_lagged_credit_research as lag
from scripts import v89_credit_history_quality as quality
from scripts.v51_continuation_seed import _is_reparse,secret_from_key
from scripts.v67_validation_research_bounds import require

V88=quality.v88
PARENT_SHA="e5b833ff827f70acb854a0298553ea9a99bc382ebacc7c0f2384d46d352548d5"

def refresh(cal,done,loader,roster,targets):
    next_day=dict(zip(cal,cal[1:]))
    candidates={}
    aggregate=Counter()
    retained=Counter()
    recovered=Counter()
    def saver(d,rows,receipts,masks,cross,arith,prev_ok,next_ok):
        audit=quality.coverage(rows,masks,roster)
        causal=lag.past_only(masks)
        past=quality.coverage(rows,causal,roster)
        values,numeric=lag.features(rows,causal,roster)
        require(numeric==past["retained_numeric"],"FACTOR_PARITY")
        for f in lag.FIELDS:
            delta=past["retained_numeric"][f]-audit["retained_numeric"][f]
            require(delta>=0,"MASK_MONOTONIC")
            recovered[f]+=delta
        retained.update(numeric)
        aggregate["complete_source_dates"]+=1
        aggregate["candidate_stock_days"]+=len(values)
        complete9=sum(all(x is not None for x in r["values"]) for r in values)
        aggregate["complete9_stock_days"]+=complete9
        signal=next_day.get(d)
        observed=None
        if signal is not None:
            cutoff=datetime.combine(datetime.fromisoformat(signal).date(),time(13,30),tzinfo=V88.v84.credit.TW)
            observed={k:lag.stamp_before(r["captured_at_utc"],cutoff) for k,r in receipts.items()}
            require(set(observed)=={"twse/credit","twse/sbl","tpex/credit","tpex/sbl"},"RECEIPT_SCOPE")
            aggregate["receipts_timing_checked"]+=len(observed)
            aggregate["receipts_observed_by_cutoff"]+=sum(observed.values())
            aggregate["all_four_observed_by_cutoff_dates"]+=int(all(observed.values()))
            aggregate["lagged_candidate_stock_days"]+=len(values)
            aggregate["lagged_complete9_stock_days"]+=complete9
        if d in targets:
            require(signal==targets[d][0] and signal not in candidates,"TARGET_LAG")
            vectors,counts=base.validate_rows(values,roster)
            require(counts==numeric,"CANDIDATE_PARITY")
            candidates[signal]=vectors
        return {"source_date":d,"signal_date":signal,"baseline_target":d in targets,
                "source_receipts":receipts,"previous_reference_checked":prev_ok,
                "next_reference_checked_audit_only":next_ok,"candidate_stock_days":len(values),
                "complete9_stock_days":complete9,"past_only_numeric":numeric,
                "past_only_quarantined_source_stock_days":len(causal),
                "audit_quarantined_source_stock_days":len(masks),
                "observed_by_cutoff":observed,"same_date_cross_source":cross,"arithmetic":arith}
    daily,links,pilot,partial=quality.audit(cal,done,loader,saver,roster)
    require(sum(len(r["source_receipts"]) for r in daily)==4*len(daily),"SOURCE_CONSERVATION")
    return candidates,{"daily_source_audit":daily,"transition_counts":links,"v85_twse_transition_parity":pilot,
                       "partial_dates":partial,"source_totals":dict(aggregate),
                       "past_only_numeric_counts":dict(retained),"future_mask_recovered_numeric":dict(recovered)}

def base_counts(daily):
    counts={}
    seen=set()
    for r in daily:
        k=r["date"],r["market"]
        require(k not in seen,"DUPLICATE_BASE_DATE_MARKET")
        seen.add(k)
        if r["base15"]:
            counts[k]=r["base15"]
    return counts

def run(root,supplement,key_hex,*,on_complete=None):
    cal=list(V88.load_frozen_calendar(root,supplement))
    require(len(cal)==1216 and cal==sorted(set(cal)),"CALENDAR")
    raw=V88.v85.safe_read(root/priority.PARENT,4*1024**2)
    require(hashlib.sha256(raw).hexdigest()==PARENT_SHA,"V91_REPORT_PIN")
    parent=json.loads(raw)
    targets=priority.target_days(parent,cal)
    secret=secret_from_key(key_hex)
    roster=V88.roster_from_archive(root,secret)
    require(len(roster)==1429 and sum(m=="twse" for m in roster.values())==901
            and not {"1589","1808"}&set(roster),"ROSTER")
    known=V88.seeds(root,secret,roster)
    key=V88.key_for(secret)
    del secret
    store=root/V88.STORE
    require(store.is_dir() and not _is_reparse(store),"STORE")
    lock=store/"RUN_LOCK"
    lock.mkdir(exist_ok=False)
    try:
        done=quality.inventory(store,cal,known)
        def loader(d):
            return quality.load_day(d,done,known,store,key,roster)
        candidates,audit=refresh(cal,done,loader,roster,targets)
        scope=priority.coverage(cal,targets,done)
        require(scope["complete_source_days"]>=83 and scope["overlap_source_dates"]>=34
                and scope["authenticated_sources"]>=332 and audit["partial_dates"]==0
                and scope["authenticated_sources"]==4*scope["complete_source_days"]
                and scope["complete_source_days"]==audit["source_totals"]["complete_source_dates"]
                and len(candidates)==scope["overlap_source_dates"]
                and audit["v85_twse_transition_parity"]=={"MATCH":10730,"DIFFERENT":38,"MISSING_ENDPOINT":44},
                "V92_MINIMUM_SCOPE")
        require(audit["source_totals"].get("receipts_observed_by_cutoff",0)==0,"HISTORICAL_TIMING_REVIEW")
        print("V93 AUTHENTICATED SOURCE SNAPSHOT",json.dumps(scope),flush=True)
    finally:
        lock.rmdir()
    p=base.Overlap(cal,candidates)
    def receive(m,s,d,source,x,y):
        p.receive(m,s,d,source,x,y)
        if on_complete is not None:
            values=candidates.get(d,{}).get((m,s))
            if values is not None and all(v is not None for v in values):
                on_complete(m,s,d,source,x,y,values)
    proof=base.join_run(root,cal,key_hex,on_lag1=receive if on_complete is not None else p.receive)
    result,meta=p.finish(proof)
    require(base_counts(result["daily"])==base_counts(parent["daily"]),"BASELINE_DAILY_PARITY")
    totals=result["totals"]
    require(totals["base15"]==base.TOTAL and totals["joined_any"]==len(p.matched)
            and totals["base15_on_v90_signal_dates"]==scope["potential_baseline_rows"]
            and totals["v90_any"]==sum(map(len,candidates.values()))
            and totals["v90_complete9"]==sum(all(x is not None for x in v)
                 for rows in candidates.values() for v in rows.values()),"JOIN_CONSERVATION")
    return {"status":"V93_REFRESHABLE_24_FACTOR_OVERLAP_COMPLETE",**meta,**scope,
            "v91_local_report_sha256":PARENT_SHA,
            "complete24_keyed_raw_feature_sha256":p.sha.hexdigest(),"fields":list(base.FIELDS),
            **result,**audit,"previous_v91_complete24":parent["totals"]["complete24"],
            "complete24_change_vs_v91":totals["complete24"]-parent["totals"]["complete24"],
            "candidate_totals_in_join_only_cover_baseline_target_dates":True,
            "next_day_masks_audit_only":True,"no_missing_imputation":True,
            "raw_sources_modified":False,"historical_publication_time_verified":False,
            "target_dates_roster_verified":False,"survivorship_bias_present":True,
            "raw_labels_not_total_return":True,"historical_five_year_coverage_verified":False,
            "actual_cutoff_eligible_24_factor_rows":0,"approved_training_rows":0,
            "approved_total_return_rows":0,"model_fit_runs":0,"actual_predictions_issued":0,
            "model_release":"BLOCKED","trade_authorized":False,"http_requests":0,
            "production_neon_writes":0,"line_messages_sent":0}

def main():
    p=argparse.ArgumentParser(description=__doc__)
    for name in ("root","calendar-supplement","vault","output"):
        p.add_argument("--"+name,type=Path,required=True)
    a=p.parse_args()
    root,out=a.root.absolute(),a.output.absolute()
    require(out.parent==root and out.name.startswith("v93-overlap-") and out.suffix==".json"
            and not out.exists() and not out.is_symlink()
            and not any(_is_reparse(x) or not x.is_dir() or (x/".git").exists() for x in (root,*root.parents)),
            "PRIVATE_OUTPUT")
    from scripts.twse_archive_key_vault import load_archive_key_hex
    key=load_archive_key_hex(a.vault)
    try:
        report=run(root,a.calendar_supplement.absolute(),key)
    finally:
        del key
    V88.v84.write_json(out,report)
    print(json.dumps({k:v for k,v in report.items() if k not in ("daily","daily_source_audit")},ensure_ascii=False,indent=2,allow_nan=False))
    print(out)

if __name__=="__main__":
    main()
