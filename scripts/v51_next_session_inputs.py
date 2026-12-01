"""Offline next-session input gate for the frozen V5.1 research models."""
import argparse
import base64
from collections import Counter
from datetime import date,datetime
import hashlib
import json
from pathlib import Path
from urllib.parse import urlsplit,parse_qsl
from scripts.v51_institutional_filtered_tail import (
    BODY,COUNTS,filtered_body,prefix_verified,scan,check_report,tail_calendar,
    DATES,MARKETS,read,decode,LIMIT,inspect,URLS,digest,load_frozen_calendar,
    tpex_template,read_bounded,write_json,validate_manifest)
from scripts.v51_institutional_gap_retrieve import parameters
from scripts.v51_institutional_daily_windows import Windows
from scripts.v51_first_period_archive_audit import (
    audit,load,verify_receipt,index,SIGNAL,PIN as LEGACY_PIN)
from scripts.v51_research_snapshot import verify,NAME,BASELINE
from scripts.v51_technical_research import SNAPSHOT_HASH
from scripts.v51_paired_ridge_research import Cohorts
from scripts.v51_daily_chip_research import normalize
from src.official_market_feed import _parse_twse
from src.tpex_dated_bulk_canary import parse_day

CHIP_DAY="2026-11-27"
TAIL_FEATURE="2591541b1aeaafe3ebfd8bbf3789da0c1ea4cde4dd0f1487e26bc6187b80b5cb"
TAIL_SCORE="9f7cf48c0427ea300daf87617b787f0b2d0bf483a0cf846f584c53ae1735d03d"
MANIFEST="d918608c43303d9fba7eb9b165eb101474ce036ea19bd086e22a45149997beff"

def verify_tail(r):
    if (r.get("status")!="HISTORICAL_FILTERED_TAIL_DUAL_MODEL_REPLAY_COMPLETE"
        or r.get("historical_cohort_rows")!=1464 or r.get("historical_cohort_by_market")!={"twse":930,"tpex":534}
        or r.get("historical_cohort_sha256")!=TAIL_FEATURE or r.get("historical_scores_sha256")!=TAIL_SCORE
        or r.get("manifest_sha256")!=MANIFEST or r.get("original_institutional_baseline_pins_verified") is not True
        or r.get("verified_candidate_market_dates")!=10 or r.get("model_release")!="BLOCKED"):
        raise ValueError("TAIL_REPLAY_DRIFT")

def new_chip(m,obj,template):
    d=CHIP_DAY
    if obj.get("market")!=m or obj.get("requested_date")!=d:
        raise ValueError("CHIP_IDENTITY")
    u=urlsplit(obj["url"])
    q=parse_qsl(u.query,keep_blank_values=True,strict_parsing=True)
    expected=parameters(m,d,template)
    if m=="twse":
        expected["selectType"]="ALLBUT0999"
    if u.scheme+"://"+u.netloc+u.path!=URLS[m] or u.fragment or len(q)!=len(expected) or dict(q)!=expected:
        raise ValueError("CHIP_SOURCE")
    raw=base64.b64decode(obj["raw_base64"],validate=True)
    if not 0<len(raw)<=LIMIT or obj["size_bytes"]!=len(raw) or obj["sha256"]!=hashlib.sha256(raw).hexdigest():
        raise ValueError("CHIP_DIGEST")
    stamp=datetime.fromisoformat(obj["captured_at_utc"])
    if stamp.utcoffset() is None or stamp.utcoffset().total_seconds()!=0:
        raise ValueError("CHIP_CAPTURE_TIME")
    counts=inspect(raw,m,d)
    if counts["ARITHMETIC_MATCH"]<500:
        raise ValueError("CHIP_COVERAGE")
    return decode(raw),counts

def market_prices(inc):
    proof=audit(inc)
    p=load(inc/"v51-prediction-archives"/("prospective-research-"+SIGNAL+".json"))["payload"]
    if digest(p)!=LEGACY_PIN:
        raise ValueError("LEGACY_ARCHIVE_DRIFT")
    roster=set(index(p["private_features"]))
    out={}
    evidence=[]
    for r in p["source_receipts"]:
        m=r["market"]
        verify_receipt(inc,r,p["archived_at"])
        a=load(inc/r["cache_file"])
        raw=base64.b64decode(a["raw_base64"],validate=True)
        if hashlib.sha256(raw).hexdigest()!=r["raw_sha256"]:
            raise ValueError("PRICE_READBACK_DRIFT")
        obj=json.loads(raw.decode("utf-8-sig"))
        day=date.fromisoformat(SIGNAL)
        bars=_parse_twse(obj,day) if m=="twse" else parse_day(obj,day,include_bars=True)["bars"]
        seen=set()
        counts=Counter()
        for b in bars:
            k=(m,b["stock_id"])
            if k in seen:
                raise ValueError("PRICE_DUPLICATE")
            seen.add(k)
            if k not in roster:
                continue
            if any(b[x] is None or b[x]<=0 for x in ("open","high","low","close","volume")):
                continue
            if not b["low"]<=min(b["open"],b["close"])<=max(b["open"],b["close"])<=b["high"]:
                raise ValueError("PRICE_OHLC")
            out[k]=b
            counts["positive_ohlcv"]+=1
        evidence.append({"market":m,"raw_sha256":r["raw_sha256"],"parsed_four_digit_bars":len(bars),
                         "legacy_eligible_roster":sum(k[0]==m for k in roster),
                         "positive_ohlcv_in_legacy_roster":counts["positive_ohlcv"]})
    return out,evidence

def roll_windows(root,calendar,admitted,*,prefix=prefix_verified):
    needed=calendar[-20:]
    if needed[-1]!=CHIP_DAY or tuple(needed[-6:-1])!=DATES or any(set(admitted[m])!=set(needed[-6:]) for m in MARKETS):
        raise ValueError("ROLLING_CALENDAR")
    sums={}
    def save(m,s,d,v):
        if d!=CHIP_DAY or (m,s) in sums:
            raise ValueError("ROLLING_WINDOW_IDENTITY")
        sums[m,s]=v
    w=Windows(needed,on_window=save)
    prefix(root,calendar,needed[:14],on_bound=w.consume)
    for m in MARKETS:
        for d in needed[-6:]:
            w.consume(m,d,admitted[m][d])
    if any(w.days[m]!=set(needed) or w.window_days[m]!={CHIP_DAY} for m in MARKETS):
        raise ValueError("ROLLING_WINDOW_COVERAGE")
    return sums,w.report()

def normalized_rows(c,sums,prices):
    if c.calendar[-1]!=CHIP_DAY:
        raise ValueError("LAG_DATE")
    i=len(c.calendar)-1
    rows=[]
    for k,v in sorted(sums.items()):
        if k not in c.bars or k not in prices:
            continue
        z=normalize(c.bars[k],i,v)
        if z is not None:
            rows.append([*k,list(z)])
    return rows

def main():
    p=argparse.ArgumentParser(description=__doc__)
    for name in ("root","calendar-supplement","vault","manifest","prior-report","tail-report","output"):
        p.add_argument("--"+name,required=True,type=Path)
    a=p.parse_args()
    if a.output.exists():
        raise ValueError("OUTPUT_EXISTS")
    verify_tail(json.loads(read_bounded(a.tail_report,LIMIT)))
    validate_manifest(json.loads(read_bounded(a.manifest,LIMIT)))
    calendar=load_frozen_calendar(a.root,a.calendar_supplement)
    tail_calendar(calendar)
    inc=a.root/"v51-institutional-incremental"
    template=tpex_template(a.root)
    rows,admitted=scan(a.root,template)
    check_report(json.loads(read_bounded(a.prior_report,LIMIT)),rows)
    for e in rows:
        if e["market"]=="twse":
            d=e["date"]
            sha,_,obj=read(inc/("twse-"+d+".json.gz"),a.root)
            if sha!=e["file_sha256"]:
                raise ValueError("TAIL_FILE_DRIFT")
            admitted["twse"][d],_=filtered_body(d,obj,BODY[d],COUNTS[d])
    prices,evidence=market_prices(inc)
    candidates=[]
    for m in MARKETS:
        path=inc/(m+"-"+CHIP_DAY+".json.gz")
        rec={"market":m,"date":CHIP_DAY,"filename":path.name}
        try:
            sha,_,obj=read(path,a.root)
            body,counts=new_chip(m,obj,template)
            admitted[m][CHIP_DAY]=body
            rec.update(status="LOCAL_HASH_BOUND_CANDIDATE",file_sha256=sha,body_sha256=obj["sha256"],counts=counts)
        except (ValueError,TypeError,KeyError,OSError,ArithmeticError) as e:
            code=str(e)
            rec.update(status="BLOCKED",error_type=type(e).__name__,
                       error_code=code if code.isascii() and code.isupper() and len(code)<80 else None)
        candidates.append(rec)
    result={"status":"NEXT_SESSION_INPUT_GATE_PARTIAL","signal_date":SIGNAL,"chip_reference_date":CHIP_DAY,
            "historical_fixture_only":True,"prior_tail_replay_verified":True,
            "price_capture_evidence":evidence,"chip_candidates":candidates,
            "chip_market_dates_verified":sum(CHIP_DAY in admitted[m] for m in MARKETS),
            "new_action_receipts_verified":False,"new_price_stored_volume_basis_verified":False,
            "independent_source_authentication":False,"current_listing_roster_verified":False,
            "historical_publication_time_verified":False,"live_feature_parity_verified":False,
            "new_predictions_issued":0,"prospective_holdout_started":False,
            "model_fit_runs":0,"http_requests":0,"production_neon_writes":0,"line_messages_sent":0,
            "model_release":"BLOCKED"}
    write_json(a.output.with_name(a.output.stem+"-inputs.json"),result)
    if result["chip_market_dates_verified"]==2:
        sums,windows=roll_windows(a.root,calendar,admitted)
        c=Cohorts(calendar)
        from scripts.twse_archive_key_vault import load_archive_key_hex
        key=load_archive_key_hex(a.vault)
        try:
            footer=verify(a.root/NAME,key,calendar,BASELINE,on_row=c.price)
        finally:
            del key
        if footer["rows_sha256"]!=SNAPSHOT_HASH:
            raise ValueError("PINNED_PRICE")
        z=normalized_rows(c,sums,prices)
        result.update(status="NEXT_SESSION_LAGGED_CHIP_INPUT_REPLAY_COMPLETE",
                      required_20_sessions=calendar[-20:],strict20_windows_by_market=windows,
                      normalized_chip_rows=len(z),normalized_chip_by_market=dict(Counter(r[0] for r in z)),
                      normalized_chip_sha256=digest(z),technical_extension_not_run=True)
    write_json(a.output,result)
    print(json.dumps(result,indent=2,allow_nan=False))

if __name__=="__main__":
    main()
