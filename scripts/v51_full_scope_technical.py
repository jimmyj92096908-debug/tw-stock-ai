"""Full-scope TPEx quote witnesses and isolated historical technical replay."""
import argparse
from collections import Counter,defaultdict
from datetime import date,datetime,timezone
from decimal import Decimal
from html.parser import HTMLParser
import hashlib
import json
from pathlib import Path
import re
import time
import requests
from scripts.v51_volume_basis_audit import (
    pinned_records,SECOND,request,second_quote,quote_params,parse_quote,parse_actions,
    replay_saved,market_prices,PRICE_PINS,scaled_prices,read_bounded,load_frozen_calendar,
    verify,NAME,BASELINE,SNAPSHOT_HASH,write_json,error_code,SOURCES,parameters,
    DAY,CHIP_DAY,SIGNAL,MARKETS,LIMIT,MAX_BYTES,_is_reparse)
from scripts.v51_next_session_technical import (
    prior,validate_manifest,Extension,volume_ratio,digest,frozen_events,collect_expanded,
    reference,RAW_HASH,ADJ_HASH,TRANSITION_HASH,PAIR_COUNTS)
from src.tpex_dated_bulk_canary import decimal_value
import numpy as np
from scripts.v51_next_session_inputs import (
    Cohorts,roll_windows,normalized_rows,new_chip,scan,check_report,tpex_template,
    filtered_body,BODY,COUNTS,read,DATES as CHIP_TAIL_DATES)
from scripts.v51_next_session_technical import CHIP_PIN
from scripts.v51_mops_daily_score import score_rows,MANIFEST

FULL_URL="https://www.tpex.org.tw/web/stock/aftertrading/daily_close_quotes/stk_quote_result.php"
FULL_MAX_BYTES=16*1024*1024
TWSE_EXTENSION_PIN="ad209e59a5c022150ad181eb05d28b80f75f603ac44658250294096d537b2653"
CHIP_FILE_PINS={
    "twse":("0c8963c5b77f8bf1126927ab68ca3e5f0e43c674974a0f2af706384a0a7de0d8",
            "388329e54a19b36c2cafbc060d687fda1bac25712b1b78f6aec01da807c9d6dc",1093),
    "tpex":("7c92ce0e1a1e13f47fa34ff18a9d84c19f516b6324e0798b181cf8b8e13249b8",
            "f717341aef897e70901361044b65d2bad717ff0100e71d12ad2b3697381b3142",755),
}
MIN_COVERAGE_NUM=9
MIN_COVERAGE_DEN=10
SCOPE="上櫃股票行情(含等價、零股、盤後、鉅額交易)"
DATES=(SECOND,CHIP_DAY,SIGNAL)
EXTRA={
    ("twse","reduction"):("2bc084ac1baf83d0dcbfd05912fa194882fa4364bf03d32dfbf56a0bcd3f9098",51,
        "2026-12-01T03:32:21.789033+00:00","EXACT_NO_MATCH_NOT_COVERAGE"),
    ("tpex","quote-second"):("3f5798b26fc92b9dbeb6447d7e5b953bca5fbe7f61da575e85964bb93fe623eb",146369,
        "2026-12-01T03:32:46.861587+00:00","PARSED_SECOND_DATED_QUOTE")}
REQUIRED={"stock_id":"代號","open":"開盤","high":"最高","low":"最低","close":"收盤","volume":"成交股數"}

class QuoteHTML(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.text=[]
        self.tables=[]
        self.table=None
        self.row=None
        self.cell=None
    def handle_starttag(self,tag,attrs):
        if tag=="table":
            if self.table is not None:
                raise ValueError("NESTED_TABLE")
            self.table=[]
        elif tag=="tr" and self.table is not None:
            self.row=[]
        elif tag in ("td","th") and self.row is not None:
            self.cell=[]
    def handle_data(self,data):
        self.text.append(data)
        if self.cell is not None:
            self.cell.append(data)
    def handle_endtag(self,tag):
        if tag in ("td","th") and self.cell is not None:
            self.row.append("".join(self.cell).strip())
            self.cell=None
        elif tag=="tr" and self.row is not None:
            self.table.append(self.row)
            self.row=None
        elif tag=="table" and self.table is not None:
            self.tables.append(self.table)
            self.table=None

def full_params(d):
    if d not in DATES:
        raise ValueError("DATE_SCOPE")
    day=date.fromisoformat(d)
    return {"d":f"{day.year-1911}/{day.month:02d}/{day.day:02d}","l":"zh-tw","o":"htm"}

def parse_full(raw,d,*,minimum=500):
    if not 0<len(raw)<=FULL_MAX_BYTES or d not in DATES:
        raise ValueError("FULL_BYTES_OR_DATE")
    try:
        body=raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        body=raw.decode("cp950")
    p=QuoteHTML()
    p.feed(body)
    p.close()
    text=re.sub(r"\s+","","".join(p.text))
    dates=set(re.findall(r"資料日期[:：](\d{2,3}/\d{1,2}/\d{1,2})",text))
    if SCOPE not in text or dates!={full_params(d)["d"]}:
        raise ValueError("FULL_SCOPE_OR_DATE")
    matches=[]
    for table in p.tables:
        for i,row in enumerate(table):
            labels=[re.sub(r"\s+","",x) for x in row]
            if set(REQUIRED.values())<=set(labels):
                if any(labels.count(v)!=1 for v in REQUIRED.values()):
                    raise ValueError("FULL_HEADER_DUPLICATE")
                matches.append((table[i+1:],{k:labels.index(v) for k,v in REQUIRED.items()}))
    if len(matches)!=1:
        raise ValueError("FULL_TABLE")
    rows,idx=matches[0]
    out={}
    seen=set()
    for r in rows:
        if len(r)<=idx["stock_id"]:
            continue
        s=r[idx["stock_id"]].strip()
        if not re.fullmatch(r"[1-9][0-9]{3}",s) or s in ("1589","1808"):
            continue
        if s in seen or len(r)<=max(idx.values()):
            raise ValueError("FULL_ROW_IDENTITY")
        seen.add(s)
        v={k:decimal_value(r[i]) for k,i in idx.items() if k!="stock_id"}
        if any(x is None for x in v.values()) or min(v.values())<=0:
            continue
        if v["volume"]!=v["volume"].to_integral_value():
            raise ValueError("FULL_VOLUME")
        b={"market":"tpex","stock_id":s,**v,"volume":int(v["volume"])}
        scaled_prices(b)
        out["tpex",s]=b
    if len(out)<minimum:
        raise ValueError("FULL_COVERAGE")
    return out

def verify_volume_report(path):
    r=json.loads(read_bounded(path,LIMIT))
    if (r.get("status")!="VOLUME_BASIS_HYPOTHESIS_AUDIT_COMPLETE"
        or r.get("signal_date")!=SIGNAL or r.get("reference_date")!=CHIP_DAY
        or r.get("source_receipts_complete")!=6 or r.get("snapshot_pin_verified") is not True
        or r.get("volume_conversion_authorized") is not False or r.get("model_release")!="BLOCKED"):
        raise ValueError("VOLUME_REPORT_DRIFT")
    by=r["reference_day_by_market"]
    if (by["twse"]["volume_hypothesis_counts"]["exact_shares"]!=914
        or by["tpex"]["volume_hypothesis_counts"]["exact_shares"]!=7
        or r["second_day_tpex"]["volume_hypothesis_counts"]["exact_shares"]!=6
        or r["two_day_tpex_stability"]["both_date_hypothesis_counts"]["exact_shares"]!=1):
        raise ValueError("VOLUME_COUNTS_DRIFT")
    records=r["additional_sources"]
    if len(records)!=2 or {(x["market"],x["kind"]) for x in records}!=set(EXTRA):
        raise ValueError("EXTRA_ROSTER")
    for x in records:
        if tuple(x.get(k) for k in ("raw_sha256","size","captured_at_utc","status"))!=EXTRA[x["market"],x["kind"]]:
            raise ValueError("EXTRA_PIN")
    return records

def witness(sig,full,regular):
    if full is None or regular is None:
        return "MISSING_SCOPE"
    vals=list(map(int,sig.split(",")))
    if tuple(vals[:4])!=scaled_prices(full) or tuple(vals[:4])!=scaled_prices(regular):
        return "OHLC_MISMATCH"
    if full["volume"]<regular["volume"]:
        return "FULL_BELOW_REGULAR"
    if vals[4]!=full["volume"]:
        return "FULL_VOLUME_MISMATCH"
    return "FULL_EXACT_SHARES"

def signal_bar(full,regular):
    if full is None or regular is None or scaled_prices(full)!=scaled_prices(regular):
        return None
    if full["volume"]<regular["volume"]:
        return None
    return {**regular,"volume":full["volume"]}

def bounded_full(chunks,limit=FULL_MAX_BYTES):
    buf=bytearray()
    for chunk in chunks:
        if len(buf)+len(chunk)>limit:
            raise ValueError("FULL_RESPONSE_LIMIT")
        buf.extend(chunk)
    if not buf:
        raise ValueError("FULL_EMPTY_RESPONSE")
    return bytes(buf)

def fetch_full(d,dest):
    params=full_params(d)
    with requests.get(FULL_URL,params=params,headers={"Accept":"text/html","User-Agent":"TwStockResearch/1.0"},
                      timeout=(10,45),stream=True,allow_redirects=False) as response:
        if response.status_code!=200:
            raise ValueError("HTTP_STATUS_"+str(response.status_code))
        raw=bounded_full(response.iter_content(65536))
    path=dest/("tpex-full-"+d+".response.html")
    with path.open("xb") as f:
        f.write(raw)
    r={"date":d,"source":FULL_URL,"params":params,"raw_sha256":hashlib.sha256(raw).hexdigest(),
       "size":len(raw),"captured_at_utc":datetime.now(timezone.utc).isoformat()}
    write_json(dest/("tpex-full-"+d+".receipt.json"),r)
    if read_bounded(path,FULL_MAX_BYTES)!=raw:
        raise ValueError("FULL_READBACK")
    return raw,r

def chip_inputs(root,calendar,tail_report):
    template=tpex_template(root)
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
    return roll_windows(root,calendar,admitted)

def join_features(technical,chip,*,signal=SIGNAL):
    def keyed(rows,width,dated):
        result={}
        for row in rows:
            if len(row)!=(4 if dated else 3):
                raise ValueError("JOIN_ROW")
            m,s=row[:2]
            k=m,s
            if (m not in MARKETS or not isinstance(s,str) or not re.fullmatch(r"[1-9][0-9]{3}",s)
                or s in ("1589","1808") or k in result or (dated and row[2]!=signal)):
                raise ValueError("JOIN_IDENTITY")
            x=row[-1]
            if len(x)!=width or not np.isfinite(np.asarray(x,dtype=float)).all():
                raise ValueError("JOIN_VECTOR")
            result[k]=[float(v) for v in x]
        return result
    t=keyed(technical,12,True)
    c=keyed(chip,3,False)
    joined=[(*k,t[k]+c[k]) for k in sorted(t.keys()&c.keys())]
    if len({s for m,s,x in joined})!=len(joined):
        raise ValueError("JOIN_CROSS_MARKET_DUPLICATE")
    return joined

def coverage_gate(rows,chip):
    joined=Counter(m for m,s,x in rows)
    eligible=Counter(m for m,s,x in chip)
    # Conservative research-only threshold, not a production approval.
    return (len(rows)>=10 and all(eligible[m]>=10 and
        joined[m]*MIN_COVERAGE_DEN>=eligible[m]*MIN_COVERAGE_NUM for m in MARKETS))

def main():
    p=argparse.ArgumentParser(description=__doc__)
    for name in ("root","calendar-supplement","vault","manifest","prior-report","first-report","resume-report","volume-report","output"):
        p.add_argument("--"+name,required=True,type=Path)
    p.add_argument("--retrieve-full-scope",action="store_true")
    p.add_argument("--institutional-tail-report",type=Path)
    p.add_argument("--scope-diagnostic-report",type=Path)
    p.add_argument("--offline-replay-report",type=Path)
    p.add_argument("--continuation-seed",type=Path)
    a=p.parse_args()
    if a.offline_replay_report:
        if a.retrieve_full_scope or not a.scope_diagnostic_report or not a.institutional_tail_report:
            p.error("Offline replay requires scope and institutional reports, without retrieval")
        from scripts.v51_continuation_seed import verify_report,saved_candidate,SeedExtension,secret_from_key,proof_for,publish
        verify_report(a.offline_replay_report)
    elif a.scope_diagnostic_report and not a.retrieve_full_scope:
        p.error("Scope diagnostic requires explicit retrieval option")
    if a.continuation_seed and (not a.offline_replay_report or a.continuation_seed.parent.resolve()!=a.root.resolve() or a.continuation_seed.exists()):
        p.error("New private seed requires offline replay and owner root")
    if a.output.exists() or _is_reparse(a.root):
        raise ValueError("OUTPUT_ROOT")
    prior(json.loads(read_bounded(a.prior_report,LIMIT)))
    manifest=validate_manifest(json.loads(read_bounded(a.manifest,LIMIT)))
    calendar=load_frozen_calendar(a.root,a.calendar_supplement)
    if calendar[-2:]!=[SECOND,CHIP_DAY]:
        raise ValueError("CALENDAR")
    prices,evidence=market_prices(a.root/"v51-institutional-incremental")
    if {x["market"]:x["raw_sha256"] for x in evidence}!=PRICE_PINS:
        raise ValueError("PRICE_PIN")
    records=pinned_records(a.first_report,a.resume_report)
    for x in verify_volume_report(a.volume_report):
        records[x["market"],x["kind"]]=(a.volume_report.with_suffix(""),x)
    regular={}
    earlier={}
    affected=set()
    for (m,k),(folder,r) in records.items():
        if k=="quote-second":
            raw,_=replay_saved(folder,r,"https://www.tpex.org.tw/www/zh-tw/afterTrading/otc",
                                {"date":"2026/11/26","type":"EW","response":"json"})
            earlier=second_quote(raw)
        else:
            source,params=quote_params(m) if k=="quote" else (SOURCES[m,k],parameters(m,DAY,DAY))
            raw,_=replay_saved(folder,r,source,params)
            if k=="quote":
                regular.update(parse_quote(m,raw))
            else:
                found,st=parse_actions(m,k,raw)
                if st!=r["status"] or len(found)!=r["observed_affected_stocks"]:
                    raise ValueError("ACTION_DRIFT")
                affected.update(found)
    if len(affected)!=2 or len(earlier)!=880:
        raise ValueError("SOURCE_COUNTS")
    dest=a.output.with_suffix("")
    dest.mkdir(exist_ok=False)
    full={}
    receipts=[]
    attempts=0
    if a.scope_diagnostic_report:
        from scripts.v51_tpex_daily_quotes_bridge import pinned_candidate,parse_full_json,fetch_candidate
    if a.retrieve_full_scope or a.offline_replay_report:
        for d in DATES:
            rec={"date":d}
            try:
                if a.offline_replay_report:
                    raw,r=saved_candidate(d,a.offline_replay_report,a.scope_diagnostic_report)
                elif a.scope_diagnostic_report and d==SECOND:
                    raw,r=pinned_candidate(a.scope_diagnostic_report)
                else:
                    if attempts:
                        time.sleep(20)
                    attempts+=1
                    raw,r=(fetch_candidate(d,dest) if a.scope_diagnostic_report else fetch_full(d,dest))
                rec.update(r)
                full[d]=(parse_full_json(raw,d) if a.scope_diagnostic_report else parse_full(raw,d))
                rec.update(status="PARSED_DATED_SCOPE_CANDIDATE" if a.scope_diagnostic_report else "PARSED_FULL_SCOPE_DATED",rows=len(full[d]))
            except (ValueError,TypeError,KeyError,OSError,ArithmeticError,requests.RequestException) as e:
                rec.update(status="BLOCKED",error_type=type(e).__name__,error_code=error_code(e))
            receipts.append(rec)
            print("TPEx full",d,rec["status"],rec.get("error_code",""),flush=True)
            if rec["status"]=="BLOCKED":
                if a.offline_replay_report:
                    raise ValueError("OFFLINE_SOURCE_REPLAY_BLOCKED")
                break
    result={"status":"FULL_SCOPE_TECHNICAL_SOURCE_STAGE","signal_date":SIGNAL,
            "reused_pinned_source_receipts":len(records),"full_scope_receipts":receipts,
            "http_request_attempts":attempts,"corporate_action_coverage_verified":False,
            "no_observed_event_not_action_free":True,"historical_fixture_only":True,
            "volume_unit_stability_verified":False,"historical_snapshot_modified":False,
            "new_predictions_issued":0,"model_fit_runs":0,"production_neon_writes":0,
            "line_messages_sent":0,"model_release":"BLOCKED","pooled_dual_market_scoring_allowed":False}
    result["tpex_daily_quotes_candidate_mode"]=bool(a.scope_diagnostic_report)
    result["tpex_full_scope_semantics_independently_verified"]=False
    result["reused_daily_quotes_receipts"]=sum(r.get("reused_saved_bytes") is True for r in receipts)
    write_json(dest/"source-stage-report.json",result)
    # Always extend TWSE. TPEx only when all three full-scope dated reports pass.
    active={k:v for k,v in prices.items() if k[0]=="twse"}
    if set(full)==set(DATES):
        for k,b in prices.items():
            if k[0]=="tpex":
                candidate=signal_bar(full[SIGNAL].get(k),b)
                if candidate is not None:
                    active[k]=candidate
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
    counts=Counter()
    tp={d:Counter() for d in (SECOND,CHIP_DAY)}
    previous={}
    acc=(SeedExtension if a.continuation_seed else Extension)(calendar,events,values,active,ratios,affected)
    c=Cohorts(calendar) if a.institutional_tail_report else None
    def consume(row):
        if c is not None:
            c.price(row)
        m,s,d,sig=row
        k=m,s
        if k in prices:
            if m=="twse" and d==CHIP_DAY:
                ratio,st=volume_ratio(sig,regular[k]) if k in regular else (None,"MISSING_QUOTE")
                counts[st]+=1
                if ratio==1:
                    ratios[k]=1
            elif m=="tpex" and d in tp and d in full:
                st=witness(sig,full[d].get(k),(earlier if d==SECOND else regular).get(k))
                tp[d][st]+=1
                if d==SECOND:
                    previous[k]=st
                elif st==previous.get(k)=="FULL_EXACT_SHARES" and k in active:
                    ratios[k]=1
        acc.consume(row)
    from scripts.twse_archive_key_vault import load_archive_key_hex
    key=load_archive_key_hex(a.vault)
    try:
        seed_secret=secret_from_key(key) if a.continuation_seed else None
        footer=verify(a.root/NAME,key,calendar,BASELINE,on_row=consume)
    finally:
        del key
    acc.flush()
    if (footer["rows_sha256"]!=SNAPSHOT_HASH or acc.raw_sha.hexdigest()!=RAW_HASH
        or acc.factor_sha.hexdigest()!=ADJ_HASH or acc.sha.hexdigest()!=TRANSITION_HASH
        or {m:acc.stats[m]["paired_vectors"] for m in MARKETS}!=PAIR_COUNTS):
        raise ValueError("ORIGINAL_FEATURE_PINS")
    if counts!={"EXACT_SHARES":914}:
        raise ValueError("TWSE_WITNESS_DRIFT")
    tw=[r for r in acc.latest if r[0]=="twse"]
    if len(tw)!=903 or digest(tw)!=TWSE_EXTENSION_PIN:
        raise ValueError("TWSE_EXTENSION_DRIFT")
    result.update(status="HISTORICAL_FULL_SCOPE_TECHNICAL_REPLAY_COMPLETE",
                  original_feature_pins_verified=True,twse_same_date_volume_counts=counts,
                  tpex_full_scope_comparison_by_date=tp,
                  tpex_three_day_source_available=set(full)==set(DATES),
                  tpex_signal_ohlc_and_scope_candidates=sum(k[0]=="tpex" for k in active),
                  tpex_two_date_exact_volume_and_signal_candidates=sum(k[0]=="tpex" for k in ratios),
                  extension_by_market=acc.extension_counts,technical_extension_rows=len(acc.latest),
                  technical_extension_by_market=dict(Counter(r[0] for r in acc.latest)),
                  technical_extension_sha256=digest(acc.latest),
                  two_day_match_not_long_term_unit_certification=True,
                  technical_and_chip_join_not_run=True)
    result["prior_twse_extension_pin_verified"]=True
    result["full_html_byte_limit"]=FULL_MAX_BYTES
    if c is not None:
        sums,windows=chip_inputs(a.root,calendar,a.institutional_tail_report)
        chip=normalized_rows(c,sums,prices)
        if len(chip)!=1448 or Counter(r[0] for r in chip)!={"twse":912,"tpex":536} or digest(chip)!=CHIP_PIN:
            raise ValueError("CHIP_REPLAY_DRIFT")
        joined=join_features(acc.latest,chip)
        counts=Counter(m for m,s,x in joined)
        tw_join=[r for r in joined if r[0]=="twse"]
        if len(tw_join)!=901 or digest(tw_join)!="c48824f9d083be84e8ba4cda016b7827e913fd73ab081730f7ed163f11dd6071":
            raise ValueError("TWSE_JOIN_DRIFT")
        result["prior_twse_join_pin_verified"]=True
        result.update(technical_and_chip_join_not_run=False,
                      normalized_chip_pin_verified=True,normalized_chip_rows=len(chip),
                      historical_joined_rows=len(joined),historical_joined_by_market=dict(counts),
                      historical_joined_feature_sha256=digest(joined),
                      research_minimum_coverage_per_market=0.9,
                      historical_pooled_scoring_gate_passed=coverage_gate(joined,chip),
                      historical_model_score_rows=0,manifest_sha256=MANIFEST,
                      prospective_holdout_started=False,live_feature_parity_verified=False)
        if coverage_gate(joined,chip):
            scores=score_rows(manifest["models"],joined)
            result.update(status="HISTORICAL_NEXT_SESSION_DUAL_MODEL_REPLAY_COMPLETE",
                          historical_model_score_rows=sum(map(len,scores.values())),
                          historical_scores_sha256=digest(scores),
                          historical_pooled_scores_recomputed=True)
        else:
            result["status"]="HISTORICAL_NEXT_SESSION_PARTIAL_FEATURE_JOIN_COMPLETE"
    if a.offline_replay_report:
        proof=proof_for(result)
        result["offline_exact_dual_model_replay_verified"]=True
        if a.continuation_seed:
            try:
                seed=publish(a.continuation_seed,seed_secret,calendar+[SIGNAL],acc.seeds,proof)
            finally:
                del seed_secret
            result.update(continuation_seed_authenticated=True,continuation_seed_bytes=a.continuation_seed.stat().st_size,
                          continuation_seed_issuers=seed["issuer_counts"],continuation_seed_records=seed["records"],
                          continuation_seed_sha256=seed["seed_records_sha256"],continuation_seed_file=a.continuation_seed.name,
                          continuation_seed_full_contiguous_adjusted_history=True,
                          next_session_institutional_inputs_not_verified=True,live_scheduler_not_enabled=True)
    write_json(a.output,result)
    print(json.dumps(result,indent=2,allow_nan=False))

if __name__=="__main__":
    main()
