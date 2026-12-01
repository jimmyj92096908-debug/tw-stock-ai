"""Isolated 20-session tail reconstruction; no training mutation or forward issuance."""
import argparse
import base64
from collections import Counter
from datetime import datetime,timezone
import hashlib
import json
from pathlib import Path
import time
from urllib.parse import urlsplit,parse_qsl,urlencode
import numpy as np
from scripts.v51_institutional_tail_cache import DATES,MARKETS,scan,envelope
from scripts.v51_institutional_gap_retrieve import URLS,parameters,inspect,tpex_template
from scripts.v51_institutional_gap_resume import fetch,error
from scripts.v51_institutional_cache_replay import read,replay,iso
from scripts.v51_institutional_cache_inventory import decode,LIMIT
from scripts.v51_institutional_daily_windows import Windows
from scripts.v51_daily_chip_research import normalize
from scripts.v51_expanded_chip_join import RAW_HASH,ADJ_HASH,TRANSITION_HASH,PAIR_COUNTS
from scripts.v51_paired_ridge_research import Cohorts
from scripts.v51_reference_factor_research import run as reference_run
from scripts.v51_research_snapshot import verify,NAME,BASELINE,enc
from scripts.v51_technical_research import SNAPSHOT_HASH
from scripts.v51_issuer_depth import load_frozen_calendar
from scripts.v51_mops_multiyear import read_bounded
from scripts.v51_mops_daily_score import validate_manifest,score_rows
from scripts.v51_issuer_3416_cash_capture import write_json

PIN="3e137e59a7e8770eecffd29ed9e76a51aee4f68f4961a4c3672bf59f5ecad4a4"
CUTOFF="2026-11-27"
TP_COUNTS=(808,800,804,781,773)

def digest(x):
    return hashlib.sha256(enc(x)).hexdigest()

def check_report(r,rows):
    if (r.get("status")!="INSTITUTIONAL_TAIL_CACHE_REVIEW_COMPLETE"
        or r.get("entries_sha256")!=PIN or digest(r["entries"])!=PIN or digest(rows)!=PIN
        or r.get("verified_candidate_market_dates")!=5
        or r.get("admitted_dates_by_market")!={"twse":[],"tpex":list(DATES)}
        or r.get("model_release")!="BLOCKED"):
        raise ValueError("PRIOR_TAIL_DRIFT")
    counts=tuple(e["counts"]["ARITHMETIC_MATCH"] for e in rows if e["market"]=="tpex")
    if counts!=TP_COUNTS:
        raise ValueError("TPEX_COUNT_DRIFT")

def local_twse(root,d,expected):
    sha,_,obj=read(root/"v51-institutional-incremental"/("twse-"+d+".json.gz"),root)
    if sha!=expected:
        raise ValueError("LOCAL_FILE_DRIFT")
    raw=base64.b64decode(obj["raw_base64"],validate=True)
    if (obj["sha256"]!=hashlib.sha256(raw).hexdigest() or obj["size_bytes"]!=len(raw)
        or not 0<len(raw)<=LIMIT or obj["market"]!="twse" or iso(obj["requested_date"])!=d):
        raise ValueError("LOCAL_ENVELOPE_DRIFT")
    u=urlsplit(obj["url"])
    q=parse_qsl(u.query,keep_blank_values=True,strict_parsing=True)
    # Only report safe metadata; never emit unknown query values or credentials.
    known={"date","selectType","response","type"}
    diag={"date":d,"file_sha256":sha,"host_is_official":u.hostname=="www.twse.com.tw",
          "path":u.path if u.path in ("/rwd/zh/fund/T86","/fund/T86","/rwd/zh/afterTrading/MI_INDEX","/exchangeReport/MI_INDEX") else "OTHER",
          "query_keys":sorted(k for k,v in q if k in known),
          "other_query_keys":sum(k not in known for k,v in q),
          "select_type":dict(q).get("selectType") if dict(q).get("selectType") in ("ALL","ALLBUT0999","ALLBUT0999S") else None,
          "body_sha256":obj["sha256"]}
    try:
        c=inspect(raw,"twse",d)
        diag["local_arithmetic_match_rows"]=c["ARITHMETIC_MATCH"]
    except (ValueError,TypeError,KeyError,ArithmeticError):
        diag["local_arithmetic_match_rows"]=None
    return diag

def tail_calendar(calendar):
    if len(calendar)<21 or calendar[-1]!=CUTOFF:
        raise ValueError("REFERENCE_CUTOFF")
    needed=calendar[-21:-1]
    if tuple(needed[-5:])!=DATES:
        raise ValueError("TAIL_CALENDAR_DRIFT")
    return needed

def rebuild_windows(root,needed,admitted,*,replayer=replay):
    if len(needed)!=20 or set(admitted)!=set(MARKETS) or any(set(admitted[m])!=set(DATES) for m in MARKETS):
        raise ValueError("TAIL_INPUT_INCOMPLETE")
    seen={m:set() for m in MARKETS}
    sums={}
    def save(m,s,d,v):
        k=(m,s)
        if d!=needed[-1] or k in sums:
            raise ValueError("TAIL_WINDOW_IDENTITY")
        sums[k]=v
    w=Windows(needed,on_window=save)
    def receive(m,d,obj):
        if d not in needed[:15] or d in seen[m]:
            raise ValueError("PREFIX_IDENTITY")
        w.consume(m,d,obj)
        seen[m].add(d)
    replayer(root,needed[:15],on_bound=receive)
    for m in MARKETS:
        if seen[m]!=set(needed[:15]):
            raise ValueError("PREFIX_INCOMPLETE")
        for d in DATES:
            w.consume(m,d,admitted[m][d])
    report=w.report()
    if any(w.days[m]!=set(needed) or w.window_days[m]!={needed[-1]} for m in MARKETS):
        raise ValueError("STRICT20_COVERAGE")
    return sums,report

def feature_rows(c,technical,sums):
    i=len(c.calendar)-2
    rows=[]
    for k,z in sorted(technical.items()):
        if k not in sums or k not in c.bars:
            continue
        v=normalize(c.bars[k],i,sums[k])
        if v is None:
            continue
        x=[*z,*v]
        if len(x)!=15 or not np.isfinite(x).all():
            raise ValueError("FEATURE_VECTOR")
        rows.append((*k,x))
    return rows

def main():
    p=argparse.ArgumentParser(description=__doc__)
    for name in ("root","calendar-supplement","vault","manifest","prior-report","output"):
        p.add_argument("--"+name,required=True,type=Path)
    p.add_argument("--retrieve-twse",action="store_true")
    a=p.parse_args()
    if a.output.exists():
        raise ValueError("OUTPUT_EXISTS")
    manifest=validate_manifest(json.loads(read_bounded(a.manifest,LIMIT)))
    calendar=load_frozen_calendar(a.root,a.calendar_supplement)
    needed=tail_calendar(calendar)
    old=json.loads(read_bounded(a.prior_report,LIMIT))
    rows,admitted=scan(a.root,tpex_template(a.root))
    check_report(old,rows)
    diagnostics=[local_twse(a.root,e["date"],e["file_sha256"]) for e in rows if e["market"]=="twse"]
    result={"status":"TAIL_SOURCE_REVIEW_PARTIAL","local_twse_diagnostics":diagnostics,
            "prior_entries_sha256":PIN,"required_20_sessions":needed,"signal_date":CUTOFF,
            "chip_reference_date":needed[-1],"http_request_attempts":0,
            "historical_fixture_only":True,"historical_publication_time_verified":False,
            "current_listing_roster_verified":False,"stored_volume_unit_not_independently_verified":True,
            "tpex_positional_schema_research_only":True,"live_feature_parity_verified":False,
            "original_cache_not_written":True,"historical_training_features_not_changed":True,
            "new_predictions_issued":0,"prospective_holdout_started":False,"model_fit_runs":0,
            "production_neon_writes":0,"line_messages_sent":0,"model_release":"BLOCKED"}
    receipts=[]
    if a.retrieve_twse:
        dest=a.output.with_suffix("")
        dest.mkdir(exist_ok=False)
        for d in DATES:
            if receipts:
                time.sleep(20)
            params=parameters("twse",d,None)
            rec={"date":d,"market":"twse","url":URLS["twse"]+"?"+urlencode(params)}
            result["http_request_attempts"]+=1
            try:
                raw=fetch(params)
                rec.update(captured_at_utc=datetime.now(timezone.utc).isoformat(),body_sha256=hashlib.sha256(raw).hexdigest())
                path=dest/("twse-"+d+".response.json")
                with path.open("xb") as f:
                    f.write(raw)
                sha,raw2,obj=read(path,a.root)
                if sha!=rec["body_sha256"]:
                    raise ValueError("READBACK")
                write_json(dest/("twse-"+d+".receipt.json"),rec)
                counts=inspect(raw2,"twse",d)
                if counts["ARITHMETIC_MATCH"]<500:
                    raise ValueError("IMPLAUSIBLY_SMALL_MARKET")
                rec.update(status="ARITHMETIC_MATCH",counts=counts)
                admitted["twse"][d]=obj
                print(f"TWSE TAIL {d}: {counts['ARITHMETIC_MATCH']} rows",flush=True)
            except (ValueError,TypeError,KeyError,OSError,ArithmeticError) as e:
                rec.update(status="BLOCKED",**error(e))
                receipts.append(rec)
                break
            receipts.append(rec)
    result["twse_retrieval_receipts"]=receipts
    result["admitted_dates_by_market"]={m:sorted(v) for m,v in admitted.items()}
    result["verified_candidate_market_dates"]=sum(map(len,admitted.values()))
    if any(set(admitted[m])!=set(DATES) for m in MARKETS):
        write_json(a.output,result)
        print(json.dumps(result,indent=2,allow_nan=False))
        return
    # Keep the source-stage report even if the user cancels the subsequent vault prompt.
    write_json(dest/"source-stage-report.json",result)
    sums,windows=rebuild_windows(a.root,needed,admitted)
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
    result.update(status="HISTORICAL_TAIL_DUAL_MODEL_REPLAY_COMPLETE",
                  strict20_windows_by_market=windows,technical_rows_by_market=dict(Counter(m for m,s in technical)),
                  historical_cohort_by_market=dict(by_market),historical_cohort_rows=len(x),
                  historical_cohort_sha256=digest(x),historical_model_score_rows=sum(map(len,scored.values())),
                  historical_scores_sha256=digest(scored),manifest_sha256=manifest["manifest_sha256"],
                  no_stale_signal_substitution=True)
    write_json(a.output,result)
    print(json.dumps(result,indent=2,allow_nan=False))

if __name__=="__main__":
    main()
