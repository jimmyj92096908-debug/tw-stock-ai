"""V113D5.2: replay original November 30 vintage, not revised quotes.

The historical seed and its original quote archive must agree exactly.
The complete pinned diagnostics must be reproduced, with only volume
differences in the recovered vintage. Both vintages remain untouched.
Advance December 1--4 only after the original joined feature pin matches.
No current prediction, training, external requests or production effects.
"""
import argparse
import hashlib
import json
from pathlib import Path
from scripts import v113d5_week_offline_feature_replay as a
from scripts import v113d51_seed_quote_diagnostics as d

v=a.v;require=a.require;daily=a.daily;seed=a.seed;full=a.full
DIAG_SHA="88085ae3a883585829e1f48c6a35139d7b94f406a57538c018971136bc00a51a"
DAY=a.DATES[0]
EXPECTED={"twse":{"seed_rows":903,"original_exact":903,"recovered_exact":829,
    "recovered_mismatch":74,"original_exact_recovered_mismatch":74},
    "tpex":{"seed_rows":583,"original_exact":583,"recovered_exact":583}}

def validate_diagnostic(r):
    require(r["status"]=="V113D51_SEED_QUOTE_DIAGNOSTICS_COMPLETE"
        and r["date"]==DAY and r["week_source_sha256"]==a.WEEK_SHA
        and r["seed_records_sha256"]==daily.SEED_PIN
        and r["seed_authenticated"] is True and r["original_source_pins_verified"] is True
        and r["seed_rows"]==1486 and r["original_mismatch_rows"]==0
        and r["recovered_mismatch_rows"]==74 and r["observed_action_seed_rows"]==0
        and r["original_all_exact"] is True and r["recovered_all_exact"] is False
        and r["counts_by_market"]==EXPECTED and r["source_vintage_selected"] is False
        and r["exact_comparison_preserved"] is True and r["feature_recomputation_executed"] is False
        and r["full_snapshot_reopened"] is False and r["real_vaults_opened"]==1
        and r["trade_authorized"] is False and r["model_release"]=="BLOCKED"
        and all(type(r[k]) is int and r[k]==0 for k in ("http_requests","model_fit_runs",
            "actual_predictions_issued","approved_training_rows","approved_total_return_rows",
            "production_neon_writes","line_messages_sent","orders_submitted")),"DIAGNOSTIC_SCOPE")
    rows=r["differences"]
    require(len(rows)==74,"DIAGNOSTIC_DETAIL_COUNT")
    ids=[]
    for row in rows:
        require(set(row)=={"market","stock_id","original_differences","recovered_differences","observed_action"}
            and row["market"]=="twse" and row["original_differences"]==[]
            and row["recovered_differences"]==["volume","raw_volume"]
            and row["observed_action"] is False,"NOT_VOLUME_ONLY_REVIEW")
        s=row["stock_id"]
        require(isinstance(s,str) and len(s)==4 and s.isascii() and s.isdigit()
            and s not in ("1589","1808"),"DIAGNOSTIC_STOCK")
        ids.append(s)
    require(ids==sorted(set(ids)),"DIAGNOSTIC_ORDER")
    return rows

def original_prices(root,folder,sources):
    original,evidence=full.market_prices(root/"v51-institutional-incremental")
    require({x["market"]:x["raw_sha256"] for x in evidence}==full.PRICE_PINS,"ORIGINAL_PRICE_PIN")
    report=v.c.b.a.pinned(folder/"report.json",a.WEEK_SHA,4*1024*1024)
    row=next(z for z in report["entries"] if a.r.key_of(z)==(DAY,"tpex","full"))
    require(row["raw_sha256"]==seed.NEW_PINS[DAY][0] and row["size"]==seed.NEW_PINS[DAY][1],
        "ORIGINAL_FULL_SCOPE_PIN")
    return {("twse","quote"):{k:b for k,b in original.items() if k[0]=="twse"},
        ("tpex","regular"):{k:b for k,b in original.items() if k[0]=="tpex"},
        ("tpex","full"):sources[DAY]["prices"]["tpex","full"]}

def select_initial(records,old_prices,new_source,diagnostic):
    rows=validate_diagnostic(diagnostic)
    counts,detail=d.diagnose(records,old_prices,new_source)
    require(counts==EXPECTED and detail==rows,"DIAGNOSTIC_REPLAY_DRIFT")
    # Select the original entire price cohort for this one date, not a
    # per-stock mixture of old and new volumes. No data is mutated.
    return {**new_source,"prices":old_prices}

def run(root,supplement,folder,capture,diagnostic_path,secret):
    diagnostic=v.c.b.a.pinned(diagnostic_path,DIAG_SHA,1024*1024)
    validate_diagnostic(diagnostic)
    sources=a.load_week(folder)
    old_prices=original_prices(root,folder,sources)
    cal=list(daily.load_frozen_calendar(root,supplement))
    require(len(cal)==1216 and cal[-1]=="2026-11-27","CALENDAR")
    chip_report=a.discover_chip_report(root)
    sums=a.prior_sums(root,cal,capture)
    cal.append(DAY)
    records,chip,state=daily.verify_states(root,secret,cal,a.seed_proof(),chip_report,with_queue=True)
    initial=select_initial(records,old_prices,sources[DAY],diagnostic)
    technical,prior_chip,joined=a.seed_join(records,sums,initial,cal)
    all_groups=a.groups(DAY,cal[-2],technical,prior_chip,joined)
    require([g["joined_feature_rows"] for g in all_groups]==[901,531],"INITIAL_MARKET_COUNTS")
    history=[{"date":DAY,"technical_state_rows":len(records),"joined_rows":len(joined),
        "next_normalized_chip_rows":len(chip),"legacy_join_exact_match":True,
        "price_vintage":"ORIGINAL_HASH_PINNED"}]
    print("V113D52",DAY,len(joined),"ORIGINAL_JOIN_EXACT",flush=True)
    for day in a.DATES[1:]:
        g,records,chip,state,counts=a.advance_one(records,chip,state,sources[day],cal,day)
        cal.append(day);all_groups.extend(g)
        n=sum(x["joined_feature_rows"] for x in g)
        history.append({"date":day,"technical_state_rows":len(records),"joined_rows":n,
            "next_normalized_chip_rows":len(chip),"extension_counts":counts,
            "price_vintage":"RECOVERED_PINNED"})
        print("V113D52",day,n,"OFFLINE_FEATURES",flush=True)
    n=sum(g["joined_feature_rows"] for g in all_groups)
    require(len(all_groups)==10 and n==sum(z["joined_rows"] for z in history),"WEEK_FEATURE_CONSERVATION")
    return {"status":"V113D52_WEEK_OFFLINE_FEATURES_COMPLETE",
        "diagnostic_report_sha256":DIAG_SHA,"week_source_sha256":a.WEEK_SHA,
        "prior_capture_sha256":a.e.CAPTURE_SHA,"initial_seed_records_sha256":daily.SEED_PIN,
        "initial_chip_ciphertext_sha256":daily.STATE_PIN,"feature_names":list(v.c.NAMES),
        "initial_join_exact_match":True,"initial_join_sha256":seed.JOIN_PIN,
        "diagnostic_exact_replay":True,"recovered_volume_difference_rows":74,
        "initial_price_vintage":"ORIGINAL_HASH_PINNED","source_vintage_selected_for_historical_replay_only":True,
        "recovered_vintage_overwritten":False,"source_candidates_replayed":45,"feature_rows":n,
        "previous_feature_cutoff":"2026-11-27","latest_common_feature_date":a.DATES[-1],
        "group_count":10,"groups":all_groups,"sessions":history,"continuation_roster_only":True,
        "new_listings_not_added":True,"observed_actions_quarantined":True,"no_missing_day_imputation":True,
        "full_snapshot_reopened":False,"real_vaults_opened":1,"independent_calendar_verified":False,
        "historical_publication_time_verified":False,"eligible_roster_verified":False,
        "corporate_action_coverage_verified":False,"prospective_predictions":0,
        "model_fit_runs":0,"actual_predictions_issued":0,"approved_training_rows":0,
        "approved_total_return_rows":0,"http_requests":0,"production_neon_writes":0,
        "line_messages_sent":0,"orders_submitted":0,"trade_authorized":False,"model_release":"BLOCKED"}

def main():
    p=argparse.ArgumentParser(description=__doc__)
    for n in ("root","calendar-supplement","sources","capture","diagnostic","vault","output"):
        p.add_argument("--"+n,type=Path,required=True)
    x=p.parse_args();root=x.root.absolute();out=x.output.absolute();diag=x.diagnostic.absolute()
    dirs=[x.calendar_supplement.absolute(),x.sources.absolute(),x.capture.absolute()]
    require(all(q.parent==root for q in dirs+[out,diag])
        and not any(v.p._is_reparse(q) or not q.is_dir() or (q/".git").exists() for q in (root,*root.parents,*dirs))
        and not v.p._is_reparse(diag) and out.suffix==".json" and not out.exists()
        and not out.is_symlink(),"PRIVATE_SCOPE")
    from scripts.twse_archive_key_vault import load_archive_key_hex
    key=load_archive_key_hex(x.vault)
    try:secret=seed.secret_from_key(key)
    finally:del key
    try:rpt=run(root,*dirs,diag,secret)
    finally:del secret
    raw=a.e.t.json_bytes(rpt)
    require(len(raw)<=16*1024*1024,"OUTPUT_SIZE")
    a.e.t.write_once(out,raw)
    print(json.dumps({**rpt,"groups":[{k:z for k,z in g.items() if k!="rows"} for g in rpt["groups"]],
        "report_sha256":hashlib.sha256(raw).hexdigest()},indent=2,allow_nan=False))
    print(out)

if __name__=="__main__":main()
