"""Offline replay of exact owner-pinned filtered TWSE tail; never prospective."""
import argparse
import base64
from collections import Counter
from datetime import datetime
import hashlib
import json
from pathlib import Path
from urllib.parse import urlsplit,parse_qsl
from scripts.v51_institutional_tail_rebuild import (
    DATES,MARKETS,CUTOFF,PIN,digest,check_report,tail_calendar,rebuild_windows,feature_rows,
    Cohorts,verify,NAME,BASELINE,SNAPSHOT_HASH,reference_run,PAIR_COUNTS,RAW_HASH,ADJ_HASH,
    TRANSITION_HASH,score_rows,validate_manifest,load_frozen_calendar,read_bounded,write_json,
    scan,tpex_template,read,decode,LIMIT,inspect,URLS)
from scripts.v51_institutional_gap_priority import PINS,date_sets
from scripts.v51_institutional_daily_windows import Windows
from scripts.v51_institutional_cache_replay import run as replay

BODY=dict(zip(DATES,(
    "daf08537b2f5aff61f7fdf632d470e79f5f12d38b2427d5471c2c5ae01133786",
    "4eb754d82ac854e09aad9947a52967ea434cf2484eefcfee6a55d4c2e35f3bc3",
    "78cdcc2d668b5f9e470cf36a7f0a5633771ecbc75766e4e3a429171262186f7d",
    "6469daf74e4cd91c6fd62f7f583400fcaf71f09b48de756c779da67eb270ef24",
    "609aa65d60b4216be28b30a1471e9e2b98886fadf4bce0be669c4cdcaa24ad19")))
COUNTS=dict(zip(DATES,(1087,1092,1082,1092,1092)))

def filtered_body(d,obj,expected_hash,expected_count):
    if d not in DATES or obj.get("market")!="twse" or obj.get("requested_date")!=d:
        raise ValueError("FILTERED_IDENTITY")
    u=urlsplit(obj["url"])
    q=parse_qsl(u.query,keep_blank_values=True,strict_parsing=True)
    if (u.scheme+"://"+u.netloc+u.path!=URLS["twse"] or u.fragment or len(q)!=3
        or dict(q)!={"date":d.replace("-",""),"selectType":"ALLBUT0999","response":"json"}):
        raise ValueError("FILTERED_URL")
    raw=base64.b64decode(obj["raw_base64"],validate=True)
    if not 0<len(raw)<=LIMIT or obj["size_bytes"]!=len(raw) or hashlib.sha256(raw).hexdigest()!=obj["sha256"] or obj["sha256"]!=expected_hash:
        raise ValueError("FILTERED_BODY_HASH")
    stamp=datetime.fromisoformat(obj["captured_at_utc"])
    if stamp.utcoffset() is None or stamp.utcoffset().total_seconds()!=0:
        raise ValueError("FILTERED_CAPTURE_TIME")
    counts=inspect(raw,"twse",d)
    if counts["ARITHMETIC_MATCH"]!=expected_count:
        raise ValueError("FILTERED_COUNT")
    return decode(raw),counts

def prefix_verified(root,calendar,needed,*,on_bound):
    # Validate the entire original daily cache against existing row and window pins
    # while passing only the exact prefix dates into the isolated reconstruction.
    available=date_sets(root,calendar)
    if not set(needed)<=available:
        raise ValueError("PREFIX_NOT_BASELINE")
    base=Windows(calendar)
    def receive(m,d,obj):
        base.consume(m,d,obj)
        if d in needed:
            on_bound(m,d,obj)
    replay(root,calendar,on_bound=receive)
    report=base.report()
    for m,p in PINS.items():
        r=report[m]
        if (r["counts"]["ARITHMETIC_MATCH"],r["counts"]["strict20_window_rows"],
            r["arithmetic_rows_sha256"],r["strict20_windows_sha256"])!=p or base.days[m]!=available:
            raise ValueError("BASELINE_DRIFT")

def main():
    p=argparse.ArgumentParser(description=__doc__)
    for name in ("root","calendar-supplement","vault","manifest","prior-report","output"):
        p.add_argument("--"+name,required=True,type=Path)
    a=p.parse_args()
    if a.output.exists():
        raise ValueError("OUTPUT_EXISTS")
    manifest=validate_manifest(json.loads(read_bounded(a.manifest,LIMIT)))
    calendar=load_frozen_calendar(a.root,a.calendar_supplement)
    needed=tail_calendar(calendar)
    old=json.loads(read_bounded(a.prior_report,LIMIT))
    rows,admitted=scan(a.root,tpex_template(a.root))
    check_report(old,rows)
    receipts=[]
    for e in rows:
        if e["market"]!="twse":
            continue
        d=e["date"]
        sha,_,obj=read(a.root/"v51-institutional-incremental"/("twse-"+d+".json.gz"),a.root)
        if sha!=e["file_sha256"]:
            raise ValueError("FILTERED_FILE_HASH")
        body,counts=filtered_body(d,obj,BODY[d],COUNTS[d])
        admitted["twse"][d]=body
        receipts.append({"date":d,"file_sha256":sha,"body_sha256":BODY[d],"counts":counts})
    if any(set(admitted[m])!=set(DATES) for m in MARKETS):
        raise ValueError("TAIL_ROSTER")
    result={"status":"FILTERED_TAIL_SOURCE_CANDIDATES_VERIFIED","prior_entries_sha256":PIN,
            "twse_filtered_receipts":receipts,"twse_source_select_type":"ALLBUT0999",
            "twse_all_scope_equivalence_verified":False,"independent_source_authentication":False,
            "required_20_sessions":needed,"signal_date":CUTOFF,"chip_reference_date":needed[-1],
            "verified_candidate_market_dates":10,"admitted_dates_by_market":{m:sorted(v) for m,v in admitted.items()},
            "historical_fixture_only":True,"historical_publication_time_verified":False,
            "current_listing_roster_verified":False,"stored_volume_unit_not_independently_verified":True,
            "tpex_positional_schema_research_only":True,"live_feature_parity_verified":False,
            "original_cache_not_written":True,"historical_training_features_not_changed":True,
            "new_predictions_issued":0,"prospective_holdout_started":False,"model_fit_runs":0,
            "http_request_attempts":0,"production_neon_writes":0,"line_messages_sent":0,"model_release":"BLOCKED"}
    write_json(a.output.with_name(a.output.stem+"-sources.json"),result)
    sums,windows=rebuild_windows(a.root,needed,admitted,
        replayer=lambda root,dates,on_bound:prefix_verified(root,calendar,dates,on_bound=on_bound))
    result["original_institutional_baseline_pins_verified"]=True
    c=Cohorts(calendar)
    technical={}
    paired=Counter()
    def pair(raw,adj):
        if raw[:3]!=adj[:3]:
            raise ValueError("PAIR_IDENTITY")
        m,s,d=adj[:3]
        paired[m]+=1
        if d==CUTOFF:
            if (m,s) in technical:
                raise ValueError("DUPLICATE_TECHNICAL")
            technical[m,s]=adj[3]
    from scripts.twse_archive_key_vault import load_archive_key_hex
    key=load_archive_key_hex(a.vault)
    try:
        footer=verify(a.root/NAME,key,calendar,BASELINE,on_row=c.price)
        if footer["rows_sha256"]!=SNAPSHOT_HASH:
            raise ValueError("PINNED_PRICE")
        proof=reference_run(a.root,calendar,key,on_pair=pair)
    finally:
        del key
    if (dict(paired)!=PAIR_COUNTS or proof["paired_raw_vector_sha256"]!=RAW_HASH
        or proof["reference_scenario_vector_sha256"]!=ADJ_HASH or proof["applied_reference_sha256"]!=TRANSITION_HASH):
        raise ValueError("PINNED_TECHNICAL")
    if Counter(m for m,s in technical)!={"twse":932,"tpex":583}:
        raise ValueError("CUTOFF_TECHNICAL_COUNT")
    x=feature_rows(c,technical,sums)
    by_market=Counter(m for m,s,z in x)
    if len(x)<10 or set(by_market)!=set(MARKETS):
        raise ValueError("DUAL_MARKET_COHORT_INCOMPLETE")
    scored=score_rows(manifest["models"],x)
    result.update(status="HISTORICAL_FILTERED_TAIL_DUAL_MODEL_REPLAY_COMPLETE",
                  strict20_windows_by_market=windows,technical_rows_by_market=dict(Counter(m for m,s in technical)),
                  historical_cohort_by_market=dict(by_market),historical_cohort_rows=len(x),
                  historical_cohort_sha256=digest(x),historical_model_score_rows=sum(map(len,scored.values())),
                  historical_scores_sha256=digest(scored),manifest_sha256=manifest["manifest_sha256"],
                  no_stale_signal_substitution=True)
    write_json(a.output,result)
    print(json.dumps(result,indent=2,allow_nan=False))

if __name__=="__main__":
    main()
