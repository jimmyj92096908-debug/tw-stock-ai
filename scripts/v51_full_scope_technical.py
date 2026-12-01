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

FULL_URL="https://www.tpex.org.tw/web/stock/aftertrading/daily_close_quotes/stk_quote_result.php"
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
    if not 0<len(raw)<=MAX_BYTES or d not in DATES:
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

def fetch_full(d,dest):
    params=full_params(d)
    raw=request(FULL_URL,params)
    path=dest/("tpex-full-"+d+".response.html")
    with path.open("xb") as f:
        f.write(raw)
    r={"date":d,"source":FULL_URL,"params":params,"raw_sha256":hashlib.sha256(raw).hexdigest(),
       "size":len(raw),"captured_at_utc":datetime.now(timezone.utc).isoformat()}
    write_json(dest/("tpex-full-"+d+".receipt.json"),r)
    if read_bounded(path,MAX_BYTES)!=raw:
        raise ValueError("FULL_READBACK")
    return raw,r

def main():
    p=argparse.ArgumentParser(description=__doc__)
    for name in ("root","calendar-supplement","vault","manifest","prior-report","first-report","resume-report","volume-report","output"):
        p.add_argument("--"+name,required=True,type=Path)
    p.add_argument("--retrieve-full-scope",action="store_true")
    a=p.parse_args()
    if a.output.exists() or _is_reparse(a.root):
        raise ValueError("OUTPUT_ROOT")
    prior(json.loads(read_bounded(a.prior_report,LIMIT)))
    validate_manifest(json.loads(read_bounded(a.manifest,LIMIT)))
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
    if a.retrieve_full_scope:
        for d in DATES:
            if attempts:
                time.sleep(20)
            attempts+=1
            rec={"date":d}
            try:
                raw,r=fetch_full(d,dest)
                rec.update(r)
                full[d]=parse_full(raw,d)
                rec.update(status="PARSED_FULL_SCOPE_DATED",rows=len(full[d]))
            except (ValueError,TypeError,KeyError,OSError,ArithmeticError,requests.RequestException) as e:
                rec.update(status="BLOCKED",error_type=type(e).__name__,error_code=error_code(e))
            receipts.append(rec)
            print("TPEx full",d,rec["status"],rec.get("error_code",""),flush=True)
            if rec["status"]=="BLOCKED":
                break
    result={"status":"FULL_SCOPE_TECHNICAL_SOURCE_STAGE","signal_date":SIGNAL,
            "reused_pinned_source_receipts":len(records),"full_scope_receipts":receipts,
            "http_request_attempts":attempts,"corporate_action_coverage_verified":False,
            "no_observed_event_not_action_free":True,"historical_fixture_only":True,
            "volume_unit_stability_verified":False,"historical_snapshot_modified":False,
            "new_predictions_issued":0,"model_fit_runs":0,"production_neon_writes":0,
            "line_messages_sent":0,"model_release":"BLOCKED","pooled_dual_market_scoring_allowed":False}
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
    acc=Extension(calendar,events,values,active,ratios,affected)
    def consume(row):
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
    write_json(a.output,result)
    print(json.dumps(result,indent=2,allow_nan=False))

if __name__=="__main__":
    main()
