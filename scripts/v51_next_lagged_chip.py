"""Build next lagged institutional state from authenticated local continuation seed."""
import argparse
import base64
from collections import Counter
from datetime import datetime,timezone,timedelta
import hashlib
import hmac
import json
import os
from pathlib import Path
import secrets
import time
from urllib.parse import urlsplit,parse_qsl
import numpy as np
import requests
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from scripts.v51_continuation_seed import (
    verify_report,proof_for,readback,secret_from_key,check_new_path,enc,
    SIGNAL,CHIP_DAY,MARKETS,digest,read_bounded,LIMIT,_is_reparse)
from scripts.v51_full_scope_technical import (
    CHIP_FILE_PINS,scan,check_report,tpex_template,filtered_body,BODY,COUNTS,read,new_chip,
    load_frozen_calendar,write_json,error_code,prior)
from scripts.v51_institutional_filtered_tail import prefix_verified
from scripts.v51_institutional_daily_windows import Windows
from scripts.v51_institutional_gap_retrieve import URLS,parameters,fetch,inspect,MAX_BYTES,decode
from scripts.v51_daily_chip_research import normalize

NEXT="2026-12-01"
SEED_PIN="91ec56f864c270ca35cee0f2b5280c79f374a0179a58961cc79840ee1b5732ca"
SEED_FILE="v51-continuation-20261130-20261201-132614658.v51seed"
SEED_BYTES=29628412
MAGIC=b"V51CHIPSTATE-AESGCM-1\n"
MAX_STATE=12_000_000

def seed_report(path):
    r=verify_report(path)
    if (r.get("continuation_seed_authenticated") is not True
        or r.get("offline_exact_dual_model_replay_verified") is not True
        or r.get("continuation_seed_records")!=1486
        or r.get("continuation_seed_issuers")!={"twse":903,"tpex":583}
        or r.get("continuation_seed_file")!=SEED_FILE
        or r.get("continuation_seed_bytes")!=SEED_BYTES
        or r.get("continuation_seed_sha256")!=SEED_PIN):
        raise ValueError("SEED_REPORT_DRIFT")
    return proof_for(r)

def query(m,template):
    p=parameters(m,SIGNAL,template)
    if m=="twse":
        p["selectType"]="ALLBUT0999"
    return p

def validate_body(raw,m):
    counts=inspect(raw,m,SIGNAL)
    if counts["ARITHMETIC_MATCH"]<500:
        raise ValueError("NEXT_CHIP_COVERAGE")
    return decode(raw),counts

def envelope(m,obj,template):
    if obj.get("market")!=m or obj.get("requested_date")!=SIGNAL:
        raise ValueError("NEXT_CHIP_IDENTITY")
    u=urlsplit(obj["url"])
    q=parse_qsl(u.query,keep_blank_values=True,strict_parsing=True)
    p=query(m,template)
    if u.scheme+"://"+u.netloc+u.path!=URLS[m] or u.fragment or len(q)!=len(p) or dict(q)!=p:
        raise ValueError("NEXT_CHIP_SOURCE")
    raw=base64.b64decode(obj["raw_base64"],validate=True)
    if not 0<len(raw)<=MAX_BYTES or len(raw)!=obj["size_bytes"] or hashlib.sha256(raw).hexdigest()!=obj["sha256"]:
        raise ValueError("NEXT_CHIP_HASH")
    stamp=datetime.fromisoformat(obj["captured_at_utc"])
    if stamp.utcoffset()!=timedelta(0) or stamp>datetime.now(timezone.utc):
        raise ValueError("NEXT_CHIP_CAPTURE")
    body,counts=validate_body(raw,m)
    return body,counts

def tail_bodies(root,tail_report,template):
    rows,admitted=scan(root,template)
    check_report(json.loads(read_bounded(tail_report,LIMIT)),rows)
    inc=root/"v51-institutional-incremental"
    for e in rows:
        if e["market"]=="twse":
            d=e["date"]
            sha,_,obj=read(inc/("twse-"+d+".json.gz"),root)
            if sha!=e["file_sha256"]:
                raise ValueError("TAIL_FILE_DRIFT")
            admitted["twse"][d],_=filtered_body(d,obj,BODY[d],COUNTS[d])
    for m,(file_sha,body_sha,n) in CHIP_FILE_PINS.items():
        sha,_,obj=read(inc/(m+"-"+CHIP_DAY+".json.gz"),root)
        if sha!=file_sha or obj["sha256"]!=body_sha:
            raise ValueError("CHIP_FILE_DRIFT")
        body,counts=new_chip(m,obj,template)
        if counts["ARITHMETIC_MATCH"]!=n:
            raise ValueError("CHIP_COUNT_DRIFT")
        admitted[m][CHIP_DAY]=body
    return admitted

def roll(root,calendar,admitted,new,prior_windows,*,prefix=prefix_verified):
    old=calendar[-20:]
    if len(old)!=20 or old[-1]!=CHIP_DAY or any(set(admitted[m])!=set(old[-6:]) for m in MARKETS) or set(new)!=set(MARKETS):
        raise ValueError("NEXT_WINDOW_CALENDAR")
    w=Windows(old+[SIGNAL])
    prefix(root,calendar,old[:14],on_bound=w.consume)
    for m in MARKETS:
        for d in old[-6:]:
            w.consume(m,d,admitted[m][d])
    if w.report()!=prior_windows or any(w.days[m]!=set(old) or w.window_days[m]!={CHIP_DAY} for m in MARKETS):
        raise ValueError("PREVIOUS_WINDOW_DRIFT")
    sums={}
    def save(m,s,d,v):
        if d!=SIGNAL or (m,s) in sums:
            raise ValueError("NEXT_WINDOW_IDENTITY")
        sums[m,s]=v
    w.on_window=save
    for m in MARKETS:
        w.consume(m,SIGNAL,new[m])
    if any(w.days[m]!=set(old+[SIGNAL]) or w.window_days[m]!={CHIP_DAY,SIGNAL} for m in MARKETS):
        raise ValueError("NEXT_WINDOW_COVERAGE")
    state=[[m,s,[list(v) for v in q]] for (m,s),(i,q) in sorted(w.states.items()) if i==20]
    return sums,state,w.report()

def chip_for(record,sums):
    k=record["market"],record["stock_id"]
    if k not in sums:
        return None
    raw=record["raw20"]
    if len(raw)!=20 or raw[-1][0]!=SIGNAL:
        raise ValueError("NEXT_PRICE_WINDOW")
    z=normalize(np.asarray([r[1:] for r in raw],dtype=np.int64),19,sums[k])
    return [*k,list(z)] if z is not None else None

def open_state(raw,secret):
    if len(raw)>MAX_STATE+100 or not raw.startswith(MAGIC):
        raise ValueError("CHIP_STATE_FORMAT")
    salt=raw[len(MAGIC):len(MAGIC)+32]
    nonce=raw[len(MAGIC)+32:len(MAGIC)+44]
    c=AESGCM(hmac.digest(secret,b"V51 institutional state v1"+salt,"sha256"))
    plain=c.decrypt(nonce,raw[len(MAGIC)+44:],MAGIC+salt)
    obj=json.loads(plain)
    if enc(obj)!=plain or len(plain)>MAX_STATE:
        raise ValueError("CHIP_STATE_CANONICAL")
    return obj

def seal(path,secret,obj):
    path=check_new_path(path)
    plain=enc(obj)
    if len(plain)>MAX_STATE:
        raise ValueError("CHIP_STATE_LIMIT")
    salt,nonce=secrets.token_bytes(32),secrets.token_bytes(12)
    c=AESGCM(hmac.digest(secret,b"V51 institutional state v1"+salt,"sha256"))
    blob=MAGIC+salt+nonce+c.encrypt(nonce,plain,MAGIC+salt)
    tmp=path.with_name(path.name+".partial-"+secrets.token_hex(8))
    created=False
    try:
        with tmp.open("xb") as f:
            created=True
            f.write(blob)
            f.flush()
            os.fsync(f.fileno())
        if open_state(read_bounded(tmp,MAX_STATE+100),secret)!=obj:
            raise ValueError("CHIP_STATE_READBACK")
        check_new_path(path)
        os.link(tmp,path)
        return hashlib.sha256(blob).hexdigest()
    finally:
        if created:
            tmp.unlink(missing_ok=True)

def main():
    p=argparse.ArgumentParser(description=__doc__)
    for name in ("root","calendar-supplement","vault","seed-report","prior-input-report","tail-report","output","state"):
        p.add_argument("--"+name,required=True,type=Path)
    p.add_argument("--retrieve-missing",action="store_true")
    a=p.parse_args()
    if _is_reparse(a.root) or a.output.exists() or a.state.parent.resolve()!=a.root.resolve():
        raise ValueError("OUTPUT_ROOT")
    check_new_path(a.state)
    proof=seed_report(a.seed_report)
    source=a.root/SEED_FILE
    if _is_reparse(source) or source.stat().st_size!=SEED_BYTES:
        raise ValueError("SEED_FILE_DRIFT")
    r=json.loads(read_bounded(a.prior_input_report,LIMIT))
    prior(r)
    calendar=load_frozen_calendar(a.root,a.calendar_supplement)
    template=tpex_template(a.root)
    admitted=tail_bodies(a.root,a.tail_report,template)
    dest=a.output.with_suffix("")
    dest.mkdir(exist_ok=False)
    result={"status":"NEXT_LAGGED_CHIP_SOURCE_PARTIAL","chip_reference_date":SIGNAL,
            "next_signal_candidate":NEXT,"http_request_attempts":0,"source_receipts":[],
            "historical_fixture_only":True,"model_release":"BLOCKED","new_predictions_issued":0,
            "model_fit_runs":0,"production_neon_writes":0,"line_messages_sent":0,
            "historical_publication_time_verified":False,"current_listing_roster_verified":False,
            "twse_all_scope_equivalence_verified":False,"live_scheduler_enabled":False}
    new={}
    for m in MARKETS:
        path=a.root/"v51-institutional-incremental"/(m+"-"+SIGNAL+".json.gz")
        rec={"market":m,"date":SIGNAL}
        try:
            if os.path.lexists(path):
                sha,_,obj=read(path,a.root)
                body,counts=envelope(m,obj,template)
                rec.update(source_mode="local_envelope",file_sha256=sha,body_sha256=obj["sha256"],captured_at_utc=obj["captured_at_utc"])
            elif a.retrieve_missing:
                if result["http_request_attempts"]:
                    time.sleep(20)
                result["http_request_attempts"]+=1
                params=query(m,template)
                raw=fetch(m,params)
                receipt={"source":URLS[m],"params":params,"raw_sha256":hashlib.sha256(raw).hexdigest(),
                         "size":len(raw),"captured_at_utc":datetime.now(timezone.utc).isoformat()}
                bp=dest/(m+".response.json")
                with bp.open("xb") as f:
                    f.write(raw)
                write_json(dest/(m+".receipt.json"),receipt)
                if read_bounded(bp,MAX_BYTES)!=raw:
                    raise ValueError("NEXT_CHIP_READBACK")
                rec.update(source_mode="new_receipt",**receipt)
                body,counts=validate_body(raw,m)
            else:
                raise ValueError("NEXT_CHIP_LOCAL_MISSING")
            new[m]=body
            rec.update(status="ARITHMETIC_CANDIDATE",counts=counts)
        except (ValueError,KeyError,TypeError,OSError,ArithmeticError,requests.RequestException) as e:
            rec.update(status="BLOCKED",error_type=type(e).__name__,error_code=error_code(e))
        result["source_receipts"].append(rec)
        print(m,SIGNAL,rec["status"],rec.get("error_code",""),flush=True)
    result["new_market_dates_verified"]=len(new)
    write_json(dest/"source-stage-report.json",result)
    if len(new)==2:
        sums,state,windows=roll(a.root,calendar,admitted,new,r["strict20_windows_by_market"])
        chip=[]
        def receive(record):
            row=chip_for(record,sums)
            if row is not None:
                chip.append(row)
        from scripts.twse_archive_key_vault import load_archive_key_hex
        key=load_archive_key_hex(a.vault)
        try:
            secret=secret_from_key(key)
        finally:
            del key
        try:
            footer=readback(source,secret,calendar+[SIGNAL],proof,on_record=receive)
            if footer["seed_records_sha256"]!=SEED_PIN or footer["issuer_counts"]!={"twse":903,"tpex":583}:
                raise ValueError("SEED_CONTENT_DRIFT")
            payload={"date":SIGNAL,"sessions":(calendar+[SIGNAL])[-20:],
                     "institutional_states":state,"normalized_chip":chip,
                     "seed_records_sha256":SEED_PIN,"source_receipts":result["source_receipts"]}
            sha=seal(a.state,secret,payload)
        finally:
            del secret
        result.update(status="NEXT_LAGGED_CHIP_STATE_RESEARCH_COMPLETE",
                      prior_window_report_exact_match=True,seed_authenticated=True,
                      historical_price_snapshot_read=False,strict20_window_counts=dict(Counter(m for m,s in sums)),
                      normalized_chip_rows=len(chip),normalized_chip_by_market=dict(Counter(r[0] for r in chip)),
                      normalized_chip_sha256=digest(chip),rolling_state_rows=len(state),
                      rolling_state_sha256=digest(state),state_ciphertext_sha256=sha,
                      state_file=a.state.name,state_bytes=a.state.stat().st_size,
                      state_authenticated_readback=True,required_sessions=payload["sessions"],
                      new_signal_price_and_action_inputs_not_verified=True)
    write_json(a.output,result)
    print(json.dumps(result,indent=2,allow_nan=False))

if __name__=="__main__":
    main()
