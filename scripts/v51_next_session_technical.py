"""Dated source witnesses and conservative next-session technical extension."""
import argparse
from collections import Counter,defaultdict
from datetime import date,datetime,timezone
from decimal import Decimal
from fractions import Fraction
import hashlib
import json
from pathlib import Path
import re
import time
import requests
from scripts.v51_next_session_inputs import (
    CHIP_DAY,SIGNAL,MARKETS,market_prices,digest,load_frozen_calendar,read_bounded,
    validate_manifest,verify,NAME,BASELINE,SNAPSHOT_HASH,LIMIT)
from scripts.v51_first_period_archive_audit import official_day
from scripts.v51_action_history_pilot import SOURCES,parameters,fetch,MAX_BYTES
from scripts.v51_action_receipt_review import (
    tables,choose,CODES,EX_DATES,RED_DATES,_parse_official_event_date)
from scripts.v51_archive_reconcile import _is_reparse,EXCLUDED
from scripts.v51_reference_factor_research import Scenario,reference,vectors
from scripts.v51_expanded_cash_evidence import frozen_events,collect_expanded
from scripts.v51_expanded_chip_join import RAW_HASH,ADJ_HASH,TRANSITION_HASH,PAIR_COUNTS
from scripts.v51_issuer_3416_cash_capture import write_json
from src.official_market_feed import TWSE_URL,_parse_twse
from src.tpex_dated_bulk_canary import ENDPOINT,parse_day

CHIP_PIN="401eac598d6f6595d0f246a6221cbadfb08f8822c91a5ec0302df67a7d594335"
PRICE_PINS={"twse":"51047d0c0359138de057e404b568f0f9f81dd63289606244e8e1108f528b064d",
            "tpex":"d061cb4bcc68012fa9d387a209905a29a10f9528f38712efc63ce6f666cfc8f4"}
DAY=date.fromisoformat(SIGNAL)
REF_DAY=date.fromisoformat(CHIP_DAY)

def prior(r):
    if (r.get("status")!="NEXT_SESSION_LAGGED_CHIP_INPUT_REPLAY_COMPLETE"
        or r.get("signal_date")!=SIGNAL or r.get("chip_reference_date")!=CHIP_DAY
        or r.get("normalized_chip_rows")!=1448 or r.get("normalized_chip_by_market")!={"twse":912,"tpex":536}
        or r.get("normalized_chip_sha256")!=CHIP_PIN or r.get("model_release")!="BLOCKED"
        or {x["market"]:x["raw_sha256"] for x in r.get("price_capture_evidence",[])}!=PRICE_PINS):
        raise ValueError("PRIOR_INPUT_DRIFT")

def quote_params(m):
    return (TWSE_URL,{"date":REF_DAY.strftime("%Y%m%d"),"type":"ALLBUT0999","response":"json"}) if m=="twse" else (
        ENDPOINT,{"date":REF_DAY.strftime("%Y/%m/%d"),"type":"EW","response":"json"})

def get_quote(m):
    url,params=quote_params(m)
    with requests.get(url,params=params,headers={"Accept":"application/json","User-Agent":"TwStockResearch/1.0"},
                      timeout=(10,35),stream=True,allow_redirects=False) as r:
        if r.status_code!=200:
            raise ValueError("QUOTE_HTTP_STATUS")
        buf=bytearray()
        for chunk in r.iter_content(65536):
            buf.extend(chunk)
            if len(buf)>MAX_BYTES:
                raise ValueError("QUOTE_RESPONSE_LIMIT")
    return bytes(buf)

def parse_quote(m,raw):
    obj=json.loads(raw.decode("utf-8-sig"))
    if official_day(obj)!=CHIP_DAY:
        raise ValueError("QUOTE_DATE")
    bars=_parse_twse(obj,REF_DAY) if m=="twse" else parse_day(obj,REF_DAY,include_bars=True)["bars"]
    out={}
    for b in bars:
        k=m,b["stock_id"]
        if k in out:
            raise ValueError("QUOTE_DUPLICATE")
        out[k]=b
    if len(out)<500:
        raise ValueError("QUOTE_COVERAGE")
    return out

def parse_actions(m,k,raw,*,expected_day=DAY):
    obj=json.loads(raw.decode("utf-8-sig"))
    if not isinstance(obj,dict):
        raise ValueError("ACTION_SCHEMA")
    status=obj.get("stat")
    if m=="twse" and status=="很抱歉，沒有符合條件的資料!":
        return set(),"EXACT_NO_MATCH_NOT_COVERAGE"
    if status not in (("OK",) if m=="twse" else ("OK","ok")):
        raise ValueError("ACTION_STATUS")
    found=set()
    for r in tables(obj,k):
        s=str(choose(r,CODES) or "").strip()
        if not re.fullmatch(r"[1-9][0-9]{3}",s) or s in EXCLUDED:
            continue
        d=_parse_official_event_date(choose(r,EX_DATES if k=="ex" else RED_DATES),market=m,kind=k,symbol=s)
        if d!=expected_day:
            raise ValueError("ACTION_OUTSIDE_DAY")
        found.add((m,s))
    return found,"PARSED_OBSERVED_EVENTS"

def scaled_prices(b):
    values=[Decimal(str(b[k]))*10000 for k in ("open","high","low","close")]
    if any(not z.is_finite() or z<=0 or z!=z.to_integral_value() for z in values):
        raise ValueError("PRICE_PRECISION")
    o,h,l,c=map(int,values)
    if not 0<l<=min(o,c)<=max(o,c)<=h<=10**12:
        raise ValueError("PRICE_BOUNDS")
    return o,h,l,c

def volume_ratio(sig,bar):
    try:
        old=list(map(int,sig.split(",")))
        if tuple(old[:4])!=scaled_prices(bar):
            return None,"OHLC_MISMATCH"
        v=bar["volume"]
        if type(v) is not int or v<=0 or old[4]<=0:
            return None,"VOLUME_INVALID"
        if v==old[4]:
            return 1,"EXACT_SHARES"
        if v==old[4]*1000:
            return 1000,"EXACT_THOUSAND_RATIO"
        return None,"VOLUME_UNEXPLAINED"
    except (ValueError,TypeError,ArithmeticError):
        return None,"PRICE_INVALID"

def extended_bar(b,ratio,scale):
    o,h,l,c=scaled_prices(b)
    v=b["volume"]
    if ratio not in (1,1000) or type(v) is not int or v<=0 or v%ratio or v//ratio>2**53-1:
        raise ValueError("INCREMENT_VOLUME")
    raw={"market":b["market"],"stock_id":b["stock_id"],"trade_date":SIGNAL,
         "open":o/10000,"high":h/10000,"low":l/10000,"close":c/10000,"volume":v//ratio}
    return {**raw,**{k:float(Fraction(z,10000)*scale) for k,z in zip(("open","high","low","close"),(o,h,l,c))}}

class Extension(Scenario):
    def __init__(self,calendar,events,values,prices,ratios,affected):
        super().__init__(calendar,events,values)
        self.prices=prices
        self.ratios=ratios
        self.affected=affected
        self.latest=[]
        self.extension_counts={m:Counter() for m in MARKETS}
    def flush(self):
        if self.raw and self.raw[-1]["trade_date"]==CHIP_DAY:
            k=(self.raw[-1]["market"],self.raw[-1]["stock_id"])
            c=self.extension_counts[k[0]]
            if k in self.prices:
                if k in self.affected:
                    c["observed_action_quarantined"]+=1
                elif k not in self.ratios:
                    c["volume_witness_missing"]+=1
                elif len(self.adjusted)<239:
                    c["warmup_insufficient"]+=1
                else:
                    try:
                        new=extended_bar(self.prices[k],self.ratios[k],self.scale)
                    except ValueError:
                        c["increment_volume_or_price_invalid"]+=1
                    else:
                        last=None
                        for v in vectors(self.adjusted+[new]):
                            last=v
                        if last is not None and last[:3]==[*k,SIGNAL]:
                            self.latest.append(last)
                            c["technical_vectors"]+=1
                        else:
                            c["technical_vector_unavailable"]+=1
        super().flush()

def capture(dest,stem,source,params,fetcher):
    raw=fetcher()
    if not isinstance(raw,bytes) or not 0<len(raw)<=MAX_BYTES:
        raise ValueError("SOURCE_BYTES")
    path=dest/(stem+".response.json")
    with path.open("xb") as f:
        f.write(raw)
    rec={"source":source,"params":params,"raw_sha256":hashlib.sha256(raw).hexdigest(),
         "size":len(raw),"captured_at_utc":datetime.now(timezone.utc).isoformat()}
    write_json(dest/(stem+".receipt.json"),rec)
    readback=read_bounded(path,MAX_BYTES)
    if readback!=raw:
        raise ValueError("SOURCE_READBACK")
    return raw,rec

TP_PINS={
    "quote":("e2108f7c81432671ebdc43e0ce18184b1c41d525d79a0e4549a2b00fce7231a7",145668,"2026-12-01T03:20:31.832545+00:00","PARSED_DATED_QUOTE",None),
    "ex":("a524ef020cc8786f90de2d34c7439c8305153e6062293e8138c25cdb80ce47b7",501,"2026-12-01T03:21:22.598254+00:00","PARSED_OBSERVED_EVENTS",0),
    "reduction":("fee066ed4b7c3dde53fc39e72e2de7d8f461d7f663cba0dd9d651a0f79533df9",1072,"2026-12-01T03:21:29.094278+00:00","PARSED_OBSERVED_EVENTS",1),
}

def error_code(e):
    if isinstance(e,requests.RequestException):
        return type(e).__name__
    code=str(e)
    return code if re.fullmatch(r"[A-Z][A-Z0-9_]{1,79}",code) else type(e).__name__

def resume_records(path):
    if _is_reparse(path) or _is_reparse(path.with_suffix("")):
        raise ValueError("RESUME_PATH")
    report=json.loads(read_bounded(path,LIMIT))
    if (report.get("status")!="TECHNICAL_EXTENSION_SOURCE_REVIEW_PARTIAL"
        or report.get("signal_date")!=SIGNAL or report.get("volume_witness_date")!=CHIP_DAY
        or report.get("http_request_attempts")!=6 or report.get("model_release")!="BLOCKED"):
        raise ValueError("RESUME_REPORT")
    rows=report["source_receipts"]
    by={(r["market"],r["kind"]):r for r in rows}
    if len(rows)!=6 or set(by)!={(m,k) for m in MARKETS for k in TP_PINS}:
        raise ValueError("RESUME_ROSTER")
    if any(by["twse",k]["status"]!="BLOCKED" for k in TP_PINS):
        raise ValueError("RESUME_TWSE_STATUS")
    result={}
    for k,(sha,size,stamp,status,n) in TP_PINS.items():
        r=by["tpex",k]
        if (r.get("raw_sha256"),r.get("size"),r.get("captured_at_utc"),r.get("status"),r.get("observed_affected_stocks"))!=(sha,size,stamp,status,n):
            raise ValueError("RESUME_TPEX_PIN")
        result[k]=r
    return result

def replay_saved(folder,record,source,params):
    stem=record["market"]+"-"+record["kind"]
    rp=folder/(stem+".receipt.json")
    bp=folder/(stem+".response.json")
    if _is_reparse(folder) or _is_reparse(rp) or _is_reparse(bp):
        raise ValueError("RECEIPT_PATH")
    expected={k:record[k] for k in ("source","params","raw_sha256","size","captured_at_utc")}
    if expected["source"]!=source or expected["params"]!=params or json.loads(read_bounded(rp,16384))!=expected:
        raise ValueError("RESUME_RECEIPT")
    raw=read_bounded(bp,MAX_BYTES)
    if len(raw)!=expected["size"] or hashlib.sha256(raw).hexdigest()!=expected["raw_sha256"]:
        raise ValueError("RESUME_BYTES")
    return raw,expected

def eligible_markets(records):
    result=[]
    for m in MARKETS:
        rows=[r for r in records if r["market"]==m]
        if len(rows)==3 and {r["kind"] for r in rows}==set(TP_PINS) and all(
            r["status"]==("PARSED_DATED_QUOTE" if r["kind"]=="quote" else "PARSED_OBSERVED_EVENTS")
            or (r["kind"]!="quote" and r["status"]=="EXACT_NO_MATCH_NOT_COVERAGE") for r in rows):
            result.append(m)
    return result

def main():
    p=argparse.ArgumentParser(description=__doc__)
    for name in ("root","calendar-supplement","vault","manifest","prior-report","output"):
        p.add_argument("--"+name,required=True,type=Path)
    p.add_argument("--retrieve-witnesses",action="store_true")
    p.add_argument("--resume-source-report",type=Path)
    p.add_argument("--retry-twse",action="store_true")
    a=p.parse_args()
    if bool(a.resume_source_report)==bool(a.retrieve_witnesses) or (a.retry_twse and not a.resume_source_report):
        p.error("Choose fresh retrieval or pinned source resume; retry only with resume")
    if a.output.exists() or _is_reparse(a.root):
        raise ValueError("OUTPUT_ROOT")
    prior(json.loads(read_bounded(a.prior_report,LIMIT)))
    validate_manifest(json.loads(read_bounded(a.manifest,LIMIT)))
    calendar=load_frozen_calendar(a.root,a.calendar_supplement)
    if calendar[-1]!=CHIP_DAY:
        raise ValueError("CALENDAR")
    prices,evidence=market_prices(a.root/"v51-institutional-incremental")
    if {r["market"]:r["raw_sha256"] for r in evidence}!=PRICE_PINS:
        raise ValueError("PRICE_PIN")
    dest=a.output.with_suffix("")
    dest.mkdir(exist_ok=False)
    result={"status":"TECHNICAL_EXTENSION_SOURCE_REVIEW_PARTIAL","signal_date":SIGNAL,
            "volume_witness_date":CHIP_DAY,"source_receipts":[],"http_request_attempts":0,
            "historical_fixture_only":True,"model_release":"BLOCKED","new_predictions_issued":0,
            "model_fit_runs":0,"production_neon_writes":0,"line_messages_sent":0,
            "corporate_action_coverage_verified":False,"no_observed_event_not_action_free":True,
            "volume_unit_stability_verified":False,"live_feature_parity_verified":False}
    quotes={}
    affected=set()
    jobs=[]
    for m in MARKETS:
        url,params=quote_params(m)
        jobs.append((m,"quote",url,params,lambda m=m:get_quote(m)))
    for m in MARKETS:
        for k in ("ex","reduction"):
            jobs.append((m,k,SOURCES[m,k],parameters(m,DAY,DAY),lambda m=m,k=k:fetch(m,k,DAY,DAY)))
    saved=resume_records(a.resume_source_report) if a.resume_source_report else {}
    result["reused_source_receipts"]=0
    result["source_resume_mode"]=bool(saved)
    stop_twse=False
    for m,k,url,params,fn in jobs:
        record={"market":m,"kind":k}
        try:
            if saved and m=="tpex":
                raw,rec=replay_saved(a.resume_source_report.with_suffix(""),saved[k],url,params)
                result["reused_source_receipts"]+=1
                record["reused_saved_bytes"]=True
            elif saved and (not a.retry_twse or stop_twse):
                record.update(status="BLOCKED",error_code="RETRY_NOT_REQUESTED_OR_STOPPED")
                result["source_receipts"].append(record)
                continue
            else:
                if result["http_request_attempts"]:
                    time.sleep(20 if saved else 5)
                result["http_request_attempts"]+=1
                raw,rec=capture(dest,m+"-"+k,url,params,fn)
            record.update(rec)
            if k=="quote":
                quotes.update(parse_quote(m,raw))
                record["status"]="PARSED_DATED_QUOTE"
            else:
                found,st=parse_actions(m,k,raw)
                affected.update(found)
                record.update(status=st,observed_affected_stocks=len(found))
        except (ValueError,TypeError,KeyError,OSError,ArithmeticError,requests.RequestException) as e:
            record.update(status="BLOCKED",error_type=type(e).__name__,error_code=error_code(e))
            if saved and m=="twse":
                stop_twse=True
            if saved and m=="tpex":
                raise
        result["source_receipts"].append(record)
        print(m,k,record["status"],flush=True)
    admitted_markets=eligible_markets(result["source_receipts"])
    result["eligible_source_markets"]=admitted_markets
    result["pooled_dual_market_scoring_allowed"]=False
    write_json(dest/"source-stage-report.json",result)
    if not admitted_markets:
        write_json(a.output,result)
        print(json.dumps(result,indent=2,allow_nan=False))
        return
    prices={k:v for k,v in prices.items() if k[0] in admitted_markets}
    events,_=frozen_events(a.root,calendar)
    values=defaultdict(set)
    def receive(e,row):
        if e not in events:
            raise ValueError("EVENT_PIN")
        if e[3]!="CAPITAL_REDUCTION":
            values[e].add(reference(row))
    candidates,proof=collect_expanded(a.root,events,on_action_row=receive)
    if len(candidates)!=6729 or proof["cross_receipt_cash_economics_disagreement"]!=0:
        raise ValueError("PINNED_CASH_BASE")
    ratios={}
    counts={m:Counter() for m in MARKETS}
    acc=Extension(calendar,events,values,prices,ratios,affected)
    def consume(row):
        m,s,d,sig=row
        k=m,s
        if d==CHIP_DAY and k in prices:
            r,st=volume_ratio(sig,quotes[k]) if k in quotes else (None,"MISSING_QUOTE")
            counts[m][st]+=1
            if r is not None:
                ratios[k]=r
        acc.consume(row)
    from scripts.twse_archive_key_vault import load_archive_key_hex
    key=load_archive_key_hex(a.vault)
    try:
        footer=verify(a.root/NAME,key,calendar,BASELINE,on_row=consume)
    finally:
        del key
    acc.flush()
    if (footer["rows_sha256"]!=SNAPSHOT_HASH or acc.raw_sha.hexdigest()!=RAW_HASH
        or acc.factor_sha.hexdigest()!=ADJ_HASH or acc.sha.hexdigest()!=TRANSITION_HASH
        or {m:acc.stats[m]["paired_vectors"] for m in MARKETS}!=PAIR_COUNTS):
        raise ValueError("ORIGINAL_FEATURE_PINS")
    result.update(status="HISTORICAL_TECHNICAL_EXTENSION_WITNESS_REVIEW_COMPLETE" if len(admitted_markets)==2 else "HISTORICAL_PARTIAL_MARKET_TECHNICAL_EXTENSION_COMPLETE",
                  original_feature_pins_verified=True,volume_comparison_by_market=counts,
                  observed_affected_stocks=len(affected),extension_by_market=acc.extension_counts,
                  technical_extension_rows=len(acc.latest),technical_extension_by_market=dict(Counter(r[0] for r in acc.latest)),
                  technical_extension_sha256=digest(acc.latest),
                  same_day_ratio_is_research_assumption=True,technical_and_chip_join_not_run=True)
    write_json(a.output,result)
    print(json.dumps(result,indent=2,allow_nan=False))

if __name__=="__main__":
    main()
