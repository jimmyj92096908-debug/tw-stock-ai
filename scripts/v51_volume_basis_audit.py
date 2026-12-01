"""Read-only volume-basis hypotheses on pinned official quotes; no conversion."""
import argparse
from collections import Counter
from datetime import date
import hashlib
import json
from pathlib import Path
import time
import requests
from scripts.v51_next_session_technical import (
    MARKETS,CHIP_DAY,SIGNAL,DAY,TP_PINS,MAX_BYTES,LIMIT,
    quote_params,parse_quote,parse_actions,replay_saved,resume_records,
    market_prices,PRICE_PINS,scaled_prices,official_day,read_bounded,
    load_frozen_calendar,verify,NAME,BASELINE,SNAPSHOT_HASH,write_json,
    capture,error_code,SOURCES,parameters,_is_reparse,ENDPOINT,parse_day)

TW_PINS={
    "quote":("d2678adeaa8790eb270e5fef2c56636b37894bc666b7cdee4fd252b9b4cca289",247769,"2026-12-01T03:24:33.804451+00:00","PARSED_DATED_QUOTE",None),
    "ex":("a86ddfccdca75fbb01519894ed6d871c5a8b48221f4aee0b964f73a7761daf3d",1982,"2026-12-01T03:25:09.111723+00:00","PARSED_OBSERVED_EVENTS",1),
}
EXT_PIN="fb1d54de0a4e4a4d57b374b238fe70dc3122642106f1f8385c93b30207eac050"
SECOND="2026-11-26"
HYPOTHESES=("exact_shares","exact_thousand","floor_thousand","half_up_thousand",
            "ceil_thousand","inverse_exact_thousand","absolute_difference_under_1000")

def hypotheses(old,new):
    if type(old) is not int or type(new) is not int or min(old,new)<=0:
        raise ValueError("VOLUME_INVALID")
    checks=(old==new,old*1000==new,old==new//1000,old==(new+500)//1000,
            old==(new+999)//1000,old==new*1000,abs(old-new)<1000)
    return {k for k,v in zip(HYPOTHESES,checks) if v}

def compare(sig,b):
    if b is None:
        return "MISSING_QUOTE",set()
    try:
        vals=list(map(int,sig.split(",")))
        if len(vals)!=5 or tuple(vals[:4])!=scaled_prices(b):
            return "OHLC_MISMATCH",set()
        return "OHLC_MATCH",hypotheses(vals[4],b["volume"])
    except (ValueError,KeyError,TypeError,ArithmeticError):
        return "INVALID_BAR",set()

def summarize(rows):
    counts=Counter(status for status,h in rows.values())
    hits=Counter(k for status,h in rows.values() if status=="OHLC_MATCH" for k in h)
    unexplained=sum(status=="OHLC_MATCH" and not h.intersection(HYPOTHESES[:6]) for status,h in rows.values())
    return {"compared_stock_rows":len(rows),"ohlc_status_counts":dict(counts),
            "volume_hypothesis_counts":{k:hits[k] for k in HYPOTHESES},
            "no_exact_or_rounding_hypothesis":unexplained,
            "hypothesis_counts_overlap":True}

def stability(a,b):
    common=a.keys()&b.keys()
    valid=[k for k in common if a[k][0]==b[k][0]=="OHLC_MATCH"]
    return {"common_stock_count":len(common),"both_ohlc_match":len(valid),
            "both_date_hypothesis_counts":{h:sum(h in a[k][1] and h in b[k][1] for k in valid) for h in HYPOTHESES},
            "no_volume_conversion_authorized":True}

def pinned_records(first,second):
    old=resume_records(first)
    r=json.loads(read_bounded(second,LIMIT))
    if (r.get("status")!="HISTORICAL_PARTIAL_MARKET_TECHNICAL_EXTENSION_COMPLETE"
        or r.get("signal_date")!=SIGNAL or r.get("volume_witness_date")!=CHIP_DAY
        or r.get("technical_extension_sha256")!=EXT_PIN or r.get("technical_extension_rows")!=7
        or r.get("original_feature_pins_verified") is not True
        or r.get("volume_comparison_by_market")!={"twse":{},"tpex":{"VOLUME_UNEXPLAINED":581,"EXACT_SHARES":7}}
        or r.get("model_release")!="BLOCKED"):
        raise ValueError("PRIOR_EXTENSION_DRIFT")
    rows=r["source_receipts"]
    by={(v["market"],v["kind"]):v for v in rows}
    if len(rows)!=6 or set(by)!={(m,k) for m in MARKETS for k in TP_PINS}:
        raise ValueError("PRIOR_SOURCE_ROSTER")
    if by["twse","reduction"].get("error_code")!="HTTP_STATUS" or by["twse","reduction"].get("status")!="BLOCKED":
        raise ValueError("PRIOR_REDUCTION_STATUS")
    out={}
    for m,pins,path in (("twse",TW_PINS,second),("tpex",TP_PINS,first)):
        for k,pin in pins.items():
            v=by[m,k]
            if tuple(v.get(n) for n in ("raw_sha256","size","captured_at_utc","status","observed_affected_stocks"))!=pin:
                raise ValueError("SOURCE_PIN")
            if m=="tpex" and {n:x for n,x in v.items() if n!="reused_saved_bytes"}!=old[k]:
                raise ValueError("REUSED_SOURCE_DRIFT")
            out[m,k]=(path.with_suffix(""),v)
    return out

def request(url,params):
    with requests.get(url,params=params,headers={"Accept":"application/json","User-Agent":"TwStockResearch/1.0"},
                      timeout=(10,35),stream=True,allow_redirects=False) as r:
        if r.status_code!=200:
            raise ValueError("HTTP_STATUS_"+str(r.status_code))
        buf=bytearray()
        for chunk in r.iter_content(65536):
            buf.extend(chunk)
            if len(buf)>MAX_BYTES:
                raise ValueError("RESPONSE_LIMIT")
    return bytes(buf)

def second_quote(raw):
    obj=json.loads(raw.decode("utf-8-sig"))
    if official_day(obj)!=SECOND:
        raise ValueError("SECOND_QUOTE_DATE")
    bars=parse_day(obj,date.fromisoformat(SECOND),include_bars=True)["bars"]
    return {(b["market"],b["stock_id"]):b for b in bars}

def main():
    p=argparse.ArgumentParser(description=__doc__)
    for name in ("root","calendar-supplement","vault","first-report","resume-report","output"):
        p.add_argument("--"+name,required=True,type=Path)
    p.add_argument("--retrieve-missing-and-second-day",action="store_true")
    a=p.parse_args()
    if a.output.exists() or _is_reparse(a.root):
        raise ValueError("OUTPUT_ROOT")
    calendar=load_frozen_calendar(a.root,a.calendar_supplement)
    if calendar[-2:]!=[SECOND,CHIP_DAY]:
        raise ValueError("CALENDAR_DRIFT")
    prices,evidence=market_prices(a.root/"v51-institutional-incremental")
    if {v["market"]:v["raw_sha256"] for v in evidence}!=PRICE_PINS:
        raise ValueError("PRICE_PIN")
    records=pinned_records(a.first_report,a.resume_report)
    quote={}
    affected=set()
    for (m,k),(folder,record) in records.items():
        source,params=quote_params(m) if k=="quote" else (SOURCES[m,k],parameters(m,DAY,DAY))
        raw,_=replay_saved(folder,record,source,params)
        if k=="quote":
            quote.update(parse_quote(m,raw))
        else:
            found,st=parse_actions(m,k,raw)
            if st!=record["status"] or len(found)!=record["observed_affected_stocks"]:
                raise ValueError("ACTION_REPLAY_DRIFT")
            affected.update(found)
    dest=a.output.with_suffix("")
    dest.mkdir(exist_ok=False)
    result={"status":"VOLUME_BASIS_HYPOTHESIS_AUDIT_COMPLETE",
            "signal_date":SIGNAL,"reference_date":CHIP_DAY,
            "reused_pinned_source_receipts":len(records),"http_request_attempts":0,
            "additional_sources":[],"historical_fixture_only":True,
            "volume_basis_verified":False,"volume_conversion_authorized":False,
            "snapshot_source_metadata_available":False,"corporate_action_coverage_verified":False,
            "no_observed_event_not_action_free":True,"new_predictions_issued":0,
            "model_fit_runs":0,"production_neon_writes":0,"line_messages_sent":0,"model_release":"BLOCKED"}
    q2={}
    if a.retrieve_missing_and_second_day:
        for m,k,url,params in (
            ("twse","reduction",SOURCES["twse","reduction"],parameters("twse",DAY,DAY)),
            ("tpex","quote-second",ENDPOINT,{"date":"2026/11/26","type":"EW","response":"json"})):
            if result["http_request_attempts"]:
                time.sleep(20)
            result["http_request_attempts"]+=1
            rec={"market":m,"kind":k}
            try:
                raw,receipt=capture(dest,m+"-"+k,url,params,lambda:request(url,params))
                rec.update(receipt)
                if k=="reduction":
                    found,status=parse_actions(m,k,raw)
                    affected.update(found)
                    rec.update(status=status,observed_affected_stocks=len(found))
                else:
                    q2=second_quote(raw)
                    rec.update(status="PARSED_SECOND_DATED_QUOTE",quote_rows=len(q2))
            except (ValueError,TypeError,KeyError,OSError,ArithmeticError,requests.RequestException) as e:
                rec.update(status="BLOCKED",error_type=type(e).__name__,error_code=error_code(e))
            result["additional_sources"].append(rec)
            print(m,k,rec["status"],rec.get("error_code",""),flush=True)
    result["source_receipts_complete"]=5+sum(r["kind"]=="reduction" and r["status"]!="BLOCKED" for r in result["additional_sources"])
    result["observed_affected_stocks"]=len(affected)
    write_json(dest/"source-stage-report.json",result)
    matched={m:{} for m in MARKETS}
    second={}
    def consume(row):
        m,s,d,sig=row
        k=m,s
        if k not in prices:
            return
        if d==CHIP_DAY:
            matched[m][k]=compare(sig,quote.get(k))
        elif d==SECOND and m=="tpex" and q2:
            second[k]=compare(sig,q2.get(k))
    from scripts.twse_archive_key_vault import load_archive_key_hex
    key=load_archive_key_hex(a.vault)
    try:
        footer=verify(a.root/NAME,key,calendar,BASELINE,on_row=consume)
    finally:
        del key
    if footer["rows_sha256"]!=SNAPSHOT_HASH:
        raise ValueError("SNAPSHOT_DRIFT")
    tp=summarize(matched["tpex"])
    if tp["compared_stock_rows"]!=588 or tp["ohlc_status_counts"]!={"OHLC_MATCH":588} or tp["volume_hypothesis_counts"]["exact_shares"]!=7 or tp["volume_hypothesis_counts"]["exact_thousand"]!=0:
        raise ValueError("PRIOR_VOLUME_COMPARISON_DRIFT")
    result.update(snapshot_pin_verified=True,reference_day_by_market={m:summarize(rows) for m,rows in matched.items()},
                  second_day=SECOND if q2 else None,second_day_tpex=summarize(second) if q2 else None,
                  two_day_tpex_stability=stability(matched["tpex"],second) if q2 else None,
                  technical_features_not_recomputed=True,pooled_dual_market_scoring_allowed=False)
    write_json(a.output,result)
    print(json.dumps(result,indent=2,allow_nan=False))

if __name__=="__main__":
    main()
