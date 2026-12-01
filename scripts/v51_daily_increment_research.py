"""Owner-run Dec 1 research scoring from the two authenticated Nov 30 seeds."""
import argparse
import gzip
from collections import Counter
from datetime import date,datetime,time as clock,timezone,timedelta
from fractions import Fraction
import hashlib
import json
from pathlib import Path
import time
import requests
from scripts.v51_next_lagged_chip import (
    seed_report,SEED_FILE,SEED_BYTES,SEED_PIN,open_state,seal,chip_for,MAX_STATE)
from scripts.v51_continuation_seed import (
    readback,secret_from_key,unpack,check_new_path,compact,publish,enc,MAX_RECORD,MAX_FILE,MAX_ISSUERS)
from scripts.v51_full_scope_technical import (
    load_frozen_calendar,read_bounded,write_json,join_features,coverage_gate,
    digest,signal_bar,MARKETS,LIMIT,_is_reparse,validate_manifest)
from scripts.v51_next_session_technical import (
    parse_actions,extended_bar,vectors,official_day,scaled_prices,capture,error_code)
from scripts.v51_tpex_daily_quotes_bridge import CANDIDATE,parse_full_json
from scripts.v51_action_history_pilot import SOURCES,parameters
from scripts.v51_volume_basis_audit import request
from scripts.v51_mops_daily_score import score_rows,MANIFEST
from src.official_market_feed import TWSE_URL,_parse_twse
from src.tpex_dated_bulk_canary import ENDPOINT,parse_day

SIGNAL="2026-12-01"
LAG="2026-11-30"
DAY=date.fromisoformat(SIGNAL)
TW=timezone(timedelta(hours=8))
STATE_FILE="v51-chip-state-20261130-20261201-133704919.v51seed"
STATE_BYTES=707085
STATE_PIN="0c6cbac0b2637a88f9542b8d0d81731c82605c6f841a6062b1d6e8b5f9812831"
CHIP_PIN="2e2f2418ca51ee29407c902143f13757256e70a5376df1f8a9c99362c322699c"
QUEUE_PIN="0e3959ab5e70319566715024c5f65d2990193aa5c81d705826c01613764f6e65"
BODY_PINS={"twse":"f1dc82990e3050fe095afdb41cd53ad6933b33f0b451d88463810583da7d20ce",
           "tpex":"c85f815e42349e6432c524eca8375c5baec7bc12344e708c5d3e409a6924c078"}

def time_gate(now):
    if now.utcoffset() is None:
        raise ValueError("CLOCK_TIMEZONE")
    local=now.astimezone(TW)
    return local.date()==DAY and local.time()>=clock(15,30)

def verify_chip_report(r):
    expected={"status":"NEXT_LAGGED_CHIP_STATE_RESEARCH_COMPLETE","chip_reference_date":LAG,
              "next_signal_candidate":SIGNAL,"new_market_dates_verified":2,
              "prior_window_report_exact_match":True,"seed_authenticated":True,
              "strict20_window_counts":{"twse":1059,"tpex":623},"normalized_chip_rows":1431,
              "normalized_chip_by_market":{"twse":901,"tpex":530},"normalized_chip_sha256":CHIP_PIN,
              "rolling_state_rows":1871,"rolling_state_sha256":QUEUE_PIN,
              "state_ciphertext_sha256":STATE_PIN,"state_file":STATE_FILE,"state_bytes":STATE_BYTES,
              "state_authenticated_readback":True,"model_release":"BLOCKED"}
    if any(r.get(k)!=v for k,v in expected.items()):
        raise ValueError("DAILY_CHIP_REPORT_DRIFT")
    receipts=r["source_receipts"]
    if len(receipts)!=2 or {v["market"]:v["raw_sha256"] for v in receipts}!=BODY_PINS:
        raise ValueError("DAILY_CHIP_SOURCE_DRIFT")

def decode_chip(root,secret,report,calendar,*,with_queue=False):
    verify_chip_report(report)
    path=root/STATE_FILE
    if _is_reparse(path):
        raise ValueError("DAILY_CHIP_PATH")
    raw=read_bounded(path,MAX_STATE+100)
    if len(raw)!=STATE_BYTES or hashlib.sha256(raw).hexdigest()!=STATE_PIN:
        raise ValueError("DAILY_CHIP_CIPHERTEXT")
    obj=open_state(raw,secret)
    if (obj.get("date")!=LAG or obj.get("sessions")!=calendar[-20:]
        or obj.get("sessions")!=report["required_sessions"] or obj.get("seed_records_sha256")!=SEED_PIN
        or obj.get("source_receipts")!=report["source_receipts"]):
        raise ValueError("DAILY_CHIP_BINDING")
    chip=obj["normalized_chip"]
    queue=obj["institutional_states"]
    if (len(chip)!=1431 or digest(chip)!=CHIP_PIN or len(queue)!=1871 or digest(queue)!=QUEUE_PIN):
        raise ValueError("DAILY_CHIP_PLAIN_DIGEST")
    sums={}
    for m,s,rows in queue:
        if len(rows)==20:
            sums[m,s]=tuple(sum(row[i] for row in rows) for i in range(3))
    if Counter(m for m,s in sums)!={"twse":1059,"tpex":623}:
        raise ValueError("DAILY_QUEUE_DRIFT")
    return (chip,sums,queue) if with_queue else (chip,sums)

def quote_jobs():
    return [
        ("twse","quote",TWSE_URL,{"date":"20261201","type":"ALLBUT0999","response":"json"}),
        ("tpex","regular",ENDPOINT,{"date":"2026/12/01","type":"EW","response":"json"}),
        ("tpex","full",CANDIDATE,{"date":"2026/12/01","response":"json"}),
        *[(m,k,SOURCES[m,k],parameters(m,DAY,DAY)) for m in MARKETS for k in ("ex","reduction")]]

def parse_price(m,k,raw):
    if k=="full":
        return parse_full_json(raw,SIGNAL,allowed_dates=(SIGNAL,))
    obj=json.loads(raw.decode("utf-8-sig"))
    if official_day(obj)!=SIGNAL:
        raise ValueError("DAILY_QUOTE_DATE")
    rows=_parse_twse(obj,DAY) if m=="twse" else parse_day(obj,DAY,include_bars=True)["bars"]
    out={}
    for b in rows:
        key=m,b["stock_id"]
        if key in out:
            raise ValueError("DAILY_QUOTE_DUPLICATE")
        if b["volume"]>0:
            scaled_prices(b)
            out[key]=b
    if len(out)<500:
        raise ValueError("DAILY_QUOTE_COVERAGE")
    return out

def advance(record,bar,calendar,*,with_state=False):
    k=record["market"],record["stock_id"]
    if (bar["market"],bar["stock_id"])!=k or calendar[-1]!=LAG:
        raise ValueError("DAILY_ADVANCE_IDENTITY")
    adjusted=unpack(record,calendar)
    scale=Fraction(int(record["scale"][0]),int(record["scale"][1]))
    new=extended_bar(bar,1,scale)
    new["trade_date"]=SIGNAL
    last=None
    for last in vectors(adjusted+[new]):
        pass
    if last is None or last[:3]!=[*k,SIGNAL]:
        raise ValueError("DAILY_VECTOR_UNAVAILABLE")
    if not with_state:
        return last
    o,_,_,c=scaled_prices(bar)
    raw20=record["raw20"][1:]+[[SIGNAL,o,c,new["volume"]]]
    state=compact(*k,scale,adjusted+[new],raw20,last)
    unpack(state,calendar+[SIGNAL],expected_signal=SIGNAL)
    return last,state

def pack_state(state):
    raw=enc(state)
    if len(raw)>MAX_RECORD:
        raise ValueError("DAILY_SEED_RECORD_LIMIT")
    return gzip.compress(raw,compresslevel=6,mtime=0)

def next_proof(technical,joined,scores,receipts):
    return {"signal_date":SIGNAL,"parent_seed_records_sha256":SEED_PIN,
            "parent_chip_ciphertext_sha256":STATE_PIN,"manifest_sha256":MANIFEST,
            "technical_extension_rows":len(technical),"technical_extension_sha256":digest(technical),
            "joined_feature_sha256":digest(joined),"research_scores_sha256":digest(scores),
            "source_receipts_sha256":digest(receipts),"research_only":True}

def verify_states(root,secret,calendar,proof,chip_report,*,with_queue=False):
    chip,sums,queue=decode_chip(root,secret,chip_report,calendar,with_queue=True)
    source=root/SEED_FILE
    if _is_reparse(source) or source.stat().st_size!=SEED_BYTES:
        raise ValueError("DAILY_SEED_FILE")
    records=[]
    reproduced=[]
    def receive(r):
        records.append(r)
        z=chip_for(r,sums)
        if z is not None:
            reproduced.append(z)
    footer=readback(source,secret,calendar,proof,on_record=receive)
    if (footer["seed_records_sha256"]!=SEED_PIN or footer["issuer_counts"]!={"twse":903,"tpex":583}
        or reproduced!=chip or digest(reproduced)!=CHIP_PIN):
        raise ValueError("DAILY_STATE_PARITY")
    return (records,chip,queue) if with_queue else (records,chip)

def run_sources(dest,result):
    prices={}
    affected=set()
    for m,k,url,params in quote_jobs():
        if result["http_request_attempts"]:
            time.sleep(20)
        if not time_gate(datetime.now(timezone.utc)):
            raise ValueError("DAILY_TIME_WINDOW_CLOSED")
        rec={"market":m,"kind":k,"date":SIGNAL}
        result["http_request_attempts"]+=1
        try:
            raw,r=capture(dest,m+"-"+k,url,params,lambda:request(url,params))
            rec.update(r)
            if k in ("quote","regular","full"):
                prices[m,k]=parse_price(m,k,raw)
                rec.update(status="PARSED_DATED_QUOTE",rows=len(prices[m,k]))
            else:
                found,status=parse_actions(m,k,raw,expected_day=DAY)
                affected.update(found)
                rec.update(status=status,observed_affected_stocks=len(found))
        except (ValueError,KeyError,TypeError,OSError,ArithmeticError,requests.RequestException) as e:
            rec.update(status="BLOCKED",error_type=type(e).__name__,error_code=error_code(e))
        result["source_receipts"].append(rec)
        print(m,k,rec["status"],rec.get("error_code",""),flush=True)
    return prices,affected

def build_rows(records,prices,affected,calendar,*,packed=None):
    technical=[]
    packed_size=0
    counts={m:Counter() for m in MARKETS}
    for r in records:
        k=r["market"],r["stock_id"]
        c=counts[k[0]]
        if k in affected:
            c["observed_action_quarantined"]+=1
            continue
        if k[0]=="twse":
            bar=prices["twse","quote"].get(k)
        else:
            bar=signal_bar(prices["tpex","full"].get(k),prices["tpex","regular"].get(k))
        if bar is None:
            c["missing_or_scope_mismatch"]+=1
            continue
        try:
            value=advance(r,bar,calendar,with_state=packed is not None)
        except (ValueError,ArithmeticError):
            c["technical_extension_blocked"]+=1
            continue
        if packed is not None:
            row,state=value
            b=pack_state(state)
            packed_size+=len(b)
            if len(packed)>=MAX_ISSUERS or packed_size>MAX_FILE:
                raise ValueError("DAILY_SEED_SIZE")
            packed.append(b)
        else:
            row=value
        technical.append(row)
        c["technical_vectors"]+=1
    return technical,counts

def main():
    p=argparse.ArgumentParser(description=__doc__)
    for n in ("root","calendar-supplement","vault","seed-report","chip-report","manifest","output"):
        p.add_argument("--"+n,required=True,type=Path)
    p.add_argument("--research-archive",type=Path)
    p.add_argument("--next-technical-seed",type=Path)
    p.add_argument("--next-chip-state",type=Path)
    p.add_argument("--completion-marker",type=Path)
    p.add_argument("--retrieve-after-close",action="store_true")
    a=p.parse_args()
    if _is_reparse(a.root) or a.output.exists() or a.output.parent.resolve()!=a.root.resolve():
        raise ValueError("DAILY_OUTPUT_ROOT")
    if a.retrieve_after_close and not a.research_archive:
        p.error("Explicit research archive required for source retrieval")
    if a.research_archive:
        if a.research_archive.parent.resolve()!=a.root.resolve():
            raise ValueError("DAILY_ARCHIVE_ROOT")
        check_new_path(a.research_archive)
    if a.next_technical_seed:
        if (not a.retrieve_after_close or not a.research_archive
            or a.next_technical_seed.parent.resolve()!=a.root.resolve()
            or a.next_technical_seed.resolve()==a.research_archive.resolve()):
            p.error("Distinct private seed requires explicit retrieval and archive")
        check_new_path(a.next_technical_seed)
    if a.next_chip_state:
        if (not a.next_technical_seed or a.next_chip_state.parent.resolve()!=a.root.resolve()
            or a.next_chip_state.resolve() in (a.next_technical_seed.resolve(),a.research_archive.resolve())):
            p.error("Distinct next chip state requires both research archive and technical seed")
        check_new_path(a.next_chip_state)
        from scripts.v51_daily_queue_advance import retrieve,advance_queue,normalized_next
    if a.completion_marker:
        if (not a.next_chip_state or a.completion_marker.parent.resolve()!=a.root.resolve()
            or a.completion_marker.resolve() in tuple(v.resolve() for v in
                (a.research_archive,a.next_technical_seed,a.next_chip_state))):
            p.error("Completion marker requires three distinct encrypted outputs")
        check_new_path(a.completion_marker)
        from scripts.v51_daily_bundle import complete
    proof=seed_report(a.seed_report)
    report=json.loads(read_bounded(a.chip_report,LIMIT))
    manifest=validate_manifest(json.loads(read_bounded(a.manifest,LIMIT)))
    calendar=load_frozen_calendar(a.root,a.calendar_supplement)+[LAG]
    result={"status":"DAILY_RESEARCH_PREFLIGHT_ONLY","signal_date":SIGNAL,"chip_reference_date":LAG,
            "manifest_sha256":MANIFEST,"model_release":"BLOCKED","new_predictions_issued":0,
            "trade_authorized":False,"prospective_holdout_started":False,"local_time_not_independently_attested":True,
            "historical_price_snapshot_read":False,"current_listing_roster_verified":False,
            "corporate_action_coverage_verified":False,"no_observed_event_not_action_free":True,
            "live_feature_parity_verified":False,"live_scheduler_enabled":False,"model_fit_runs":0,
            "production_neon_writes":0,"line_messages_sent":0,"http_request_attempts":0,"source_receipts":[]}
    from scripts.twse_archive_key_vault import load_archive_key_hex
    key=load_archive_key_hex(a.vault)
    try:
        secret=secret_from_key(key)
    finally:
        del key
    try:
        records,chip,queue=verify_states(a.root,secret,calendar,proof,report,with_queue=True)
        result.update(technical_seed_authenticated=True,chip_state_authenticated=True,
                      normalized_chip_reproduced=True,seed_rows=len(records),normalized_chip_rows=len(chip),
                      local_after_close_gate_passed=time_gate(datetime.now(timezone.utc)))
        if a.retrieve_after_close and result["local_after_close_gate_passed"]:
            dest=a.output.with_suffix("")
            dest.mkdir(exist_ok=False)
            prices,affected=run_sources(dest,result)
            write_json(dest/"source-stage-report.json",result)
            if len(result["source_receipts"])==7 and all(r["status"]!="BLOCKED" for r in result["source_receipts"]):
                packed=[] if a.next_technical_seed else None
                technical,counts=build_rows(records,prices,affected,calendar,packed=packed)
                joined=join_features(technical,chip,signal=SIGNAL)
                passed=coverage_gate(joined,chip)
                result.update(status="DAILY_RESEARCH_FEATURES_REVIEW_COMPLETE",
                              technical_rows=len(technical),technical_by_market=dict(Counter(r[0] for r in technical)),
                              extension_counts=counts,joined_rows=len(joined),joined_by_market=dict(Counter(r[0] for r in joined)),
                              technical_sha256=digest(technical),joined_sha256=digest(joined),
                              research_coverage_gate_passed=passed,research_score_rows=0)
                if passed and time_gate(datetime.now(timezone.utc)):
                    scores=score_rows(manifest["models"],joined)
                    payload={"archive_type":"LOCAL_DATED_RESEARCH_SCORES_UNAPPROVED","signal_date":SIGNAL,
                             "chip_reference_date":LAG,"local_archived_utc":datetime.now(timezone.utc).isoformat(),
                             "manifest_sha256":MANIFEST,"technical_seed_records_sha256":SEED_PIN,
                             "chip_ciphertext_sha256":STATE_PIN,"source_receipts":result["source_receipts"],
                             "feature_rows":[list(r) for r in joined],"scores":scores,
                             "trade_authorized":False,"prospective_holdout_started":False}
                    sha=seal(a.research_archive,secret,payload)
                    result.update(status="DAILY_RESEARCH_SCORES_ENCRYPTED",
                                  research_score_rows=sum(map(len,scores.values())),research_scores_sha256=digest(scores),
                                  archive_ciphertext_sha256=sha,archive_file=a.research_archive.name,
                                  archive_authenticated_readback=True,next_technical_seed_not_published=True)
                    if a.next_technical_seed:
                        proof2=next_proof(technical,joined,scores,result["source_receipts"])
                        if len(packed)!=len(technical):
                            raise ValueError("DAILY_SEED_COUNT")
                        seed=publish(a.next_technical_seed,secret,calendar+[SIGNAL],packed,proof2,expected_signal=SIGNAL)
                        result.update(next_technical_seed_not_published=False,
                                      next_technical_seed_authenticated=True,
                                      next_technical_seed_records=seed["records"],
                                      next_technical_seed_issuers=seed["issuer_counts"],
                                      next_technical_seed_records_sha256=seed["seed_records_sha256"],
                                      next_technical_seed_proof=proof2,
                                      next_technical_seed_file=a.next_technical_seed.name,
                                      next_technical_seed_bytes=a.next_technical_seed.stat().st_size,
                                      next_institutional_state_not_published=True)
                        if a.next_chip_state:
                            new_bodies,chip_receipts,attempts=retrieve(dest,SIGNAL,time_gate)
                            result.update(next_chip_source_receipts=chip_receipts,
                                          next_chip_http_request_attempts=attempts,
                                          total_http_request_attempts=result["http_request_attempts"]+attempts)
                            if len(new_bodies)==2:
                                sessions=(calendar+[SIGNAL])[-20:]
                                next_queue,sums,stats=advance_queue(calendar[-20:],SIGNAL,queue,new_bodies)
                                next_chip=normalized_next(packed,sums,SIGNAL)
                                state={"date":SIGNAL,"sessions":sessions,"institutional_states":next_queue,
                                       "normalized_chip":next_chip,"seed_records_sha256":seed["seed_records_sha256"],
                                       "source_receipts":chip_receipts,
                                       "parent_chip_ciphertext_sha256":STATE_PIN,
                                       "research_only":True}
                                state_sha=seal(a.next_chip_state,secret,state)
                                result.update(status="DAILY_RESEARCH_AND_BOTH_NEXT_STATES_ENCRYPTED",
                                              next_institutional_state_not_published=False,
                                              next_chip_state_authenticated=True,
                                              next_chip_state_file=a.next_chip_state.name,
                                              next_chip_state_bytes=a.next_chip_state.stat().st_size,
                                              next_chip_ciphertext_sha256=state_sha,
                                              next_chip_queue_rows=len(next_queue),
                                              next_chip_queue_sha256=digest(next_queue),
                                              next_chip_strict20_by_market=dict(Counter(m for m,s in sums)),
                                              next_chip_normalized_rows=len(next_chip),
                                              next_chip_normalized_by_market=dict(Counter(r[0] for r in next_chip)),
                                              next_chip_normalized_sha256=digest(next_chip),
                                              next_chip_daily_window_report=stats,
                                              next_chip_sessions=sessions)
                                if a.completion_marker:
                                    marker,marker_sha=complete(a.root,secret,calendar+[SIGNAL],manifest,chip,result,
                                        a.research_archive,a.next_technical_seed,a.next_chip_state,a.completion_marker)
                                    result.update(completion_marker_authenticated=True,
                                                  completion_marker_file=a.completion_marker.name,
                                                  completion_marker_sha256=marker_sha,
                                                  completed_bundle_payload_sha256=digest(marker),
                                                  status="DAILY_RESEARCH_BUNDLE_COMMITTED")
                            else:
                                result["status"]="DAILY_RESEARCH_SCORES_ENCRYPTED_NEXT_CHIP_PARTIAL"
            else:
                result["status"]="DAILY_RESEARCH_SOURCE_PARTIAL"
    finally:
        del secret
    write_json(a.output,result)
    print(json.dumps(result,indent=2,allow_nan=False))

if __name__=="__main__":
    main()
