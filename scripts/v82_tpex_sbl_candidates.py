"""Bounded official TPEx SBL CSV probe and offline credit cross-check.
No historical imputation, unit conversion, or training admission.
"""
import argparse
from collections import Counter
import csv
from datetime import datetime,date,timezone
import hashlib
import hmac
import io
import json
from pathlib import Path
import re
from scripts import v80_credit_source_candidates as credit
from scripts import v81_sbl_source_candidates as sbl
from scripts.v51_tdcc_probe import roster_from_archive
from scripts.v51_continuation_seed import _is_reparse,read_bounded,secret_from_key
from scripts.v51_next_lagged_chip import seal,open_state,MAX_STATE
from scripts.v51_daily_bundle import file_meta
from scripts.v67_validation_research_bounds import require

DAY=credit.DAY
URL="https://www.tpex.org.tw/web/stock/margin_trading/margin_sbl/margin_sbl_result.php"
PARAMS={"l":"zh-tw","o":"data"}
FIELDS=("資料日期","股票代號","股票名稱","融券前日餘額","融券賣出","融券買進","融券現券",
        "融券當日餘額","融券限額","借券賣出前日餘額","借券賣出當日賣出","借券賣出當日還券",
        "借券賣出當日調整數額","借券賣出當日餘額","次一營業日可借券賣出限額","備註")
V80="v80-credit-candidates-repaired-20261203-044753-900"
V81="v81-sbl-candidates-20261203-045126-160"
PINS={"twse":("ff6dabd7a41c95621d4c2deb261386292c1abb0defb9a4da263a7ea78655af8e",102999),
      "tpex":("a0a6c4504b5f2c07972d0c0d4f0c00836d289f55fc7f0e096b2c7e7a96986f4d",553855)}
SBL_PIN=("8d8a68c3c2f7ea4a4787359d492824f78d88a081df7347532c37287f8253fd52",151312)

def decode(raw):
    require(isinstance(raw,bytes) and 0<len(raw)<=credit.MAX,"TP_SBL_INPUT")
    try:
        return raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        return raw.decode("cp950")

def report_day(s):
    require(isinstance(s,str),"TP_SBL_DATE")
    s=s.strip()
    m=re.fullmatch(r"(\d{3}|\d{4})/(\d{2})/(\d{2})",s)
    if m:
        y,mo,d=m.groups()
        s=f"{int(y)+(1911 if len(y)==3 else 0):04d}-{mo}-{d}"
    return credit.day(s)

def parse(raw,roster):
    reader=csv.reader(io.StringIO(decode(raw)),strict=True)
    fields=[s.strip() for s in next(reader,[])]
    require(len(fields)==len(FIELDS) and set(fields)==set(FIELDS),"TP_SBL_HEADER")
    order=[fields.index(k) for k in FIELDS]
    seen=set()
    blocked=Counter()
    accepted=[]
    nrows=0
    for row in reader:
        nrows+=1
        require(nrows<=6000 and len(row)==len(fields),"TP_SBL_ROW_WIDTH")
        values=[row[i].strip() for i in order]
        report_day(values[0])
        s=values[1]
        if roster.get(s)!="tpex":
            continue
        require(s not in seen and s not in ("1589","1808"),"TP_SBL_DUPLICATE_OR_EXCLUDED")
        seen.add(s)
        try:
            c=sbl.candidate(values[1:])
            c["market"]="tpex"
            if all(v is None for v in c["values"]):
                blocked["NO_NUMERIC_FACTOR"]+=1
            else:
                accepted.append(c)
        except ValueError as e:
            blocked[str(e)]+=1
    require(nrows>=100,"TP_SBL_SOURCE_ROWS")
    n=sum(m=="tpex" for m in roster.values())
    blocked["NO_SOURCE_ROW"]+=n-len(seen)
    require(len(accepted)+sum(blocked.values())==n,"TP_SBL_CONSERVATION")
    return sorted(accepted,key=lambda r:r["stock_id"]),{"source_rows":nrows,"roster_rows":n,
        "matched_source_rows":len(seen),"candidate_rows":len(accepted),"blocked_counts":dict(blocked),
        "factor_numeric_counts":{f:sum(r["values"][i] is not None for r in accepted)
                                 for i,f in enumerate(sbl.FACTORS)}}

def compare(credit_rows,sbl_rows):
    by={(r["market"],r["stock_id"]):r for r in credit_rows}
    require(len(by)==len(credit_rows),"CREDIT_DUPLICATE")
    counts=Counter()
    for r in sbl_rows:
        c=by.get((r["market"],r["stock_id"]))
        if c is None:
            counts["NO_CREDIT_CANDIDATE"]+=1
            continue
        a=c["reported_balances"]["short"]
        b=r["margin_short_balance"]
        if a is None or b is None:
            counts["MISSING_BALANCE"]+=1
        elif a==b==0:
            counts["BOTH_ZERO_UNINFORMATIVE"]+=1
        elif a==b:
            counts["EQUAL_NONZERO"]+=1
        elif a>0 and b==a*1000:
            counts["SBL_1000_TIMES_CREDIT"]+=1
        elif b>0 and a==b*1000:
            counts["CREDIT_1000_TIMES_SBL"]+=1
        else:
            counts["OTHER_DIFFERENCE"]+=1
    require(sum(counts.values())==len(sbl_rows),"COMPARE_CONSERVATION")
    return dict(counts)

def pinned(root,folder,name,pin):
    p=root/folder/name
    require(not any(_is_reparse(x) for x in (p,p.parent)),"SOURCE_REPARSE")
    raw=read_bounded(p,credit.MAX)
    require((hashlib.sha256(raw).hexdigest(),len(raw))==pin,"SOURCE_PIN")
    return raw

def prior(root,roster):
    raws={m:pinned(root,V80+"-sources",m+".json",p) for m,p in PINS.items()}
    c={m:credit.parse(m,raw,roster)[0] for m,raw in raws.items()}
    t,meta=sbl.parse(pinned(root,V81+"-sources","source.json",SBL_PIN),roster)
    require(len(c["twse"])==874 and len(c["tpex"])==507 and len(t)==864,"PRIOR_COUNTS")
    raw_tp=json.loads(raws["tpex"].decode("utf-8-sig"))
    # Report source field names only; no guessed previous-balance mapping.
    keysets=Counter(tuple(sorted(r)) for r in raw_tp if isinstance(r,dict))
    return c,t,{"twse_credit_sbl_balance_comparison":compare(c["twse"],t),
        "tpex_credit_schema_shapes":[{"fields":list(k),"rows":v} for k,v in sorted(keysets.items())],
        "tpex_credit_previous_balance_mapping_approved":False}

def fetch():
    import requests
    with requests.get(URL,params=PARAMS,headers={"User-Agent":"TaiwanStockResearch/1.0","Accept":"text/csv"},
                      timeout=(15,60),allow_redirects=False,stream=True) as r:
        require(r.status_code==200,"TP_SBL_HTTP_"+str(r.status_code))
        out=bytearray()
        for chunk in r.iter_content(65536):
            out.extend(chunk)
            require(len(out)<=credit.MAX,"TP_SBL_RESPONSE_LIMIT")
    require(bool(out),"TP_SBL_EMPTY")
    return bytes(out)

def run(root,secret,out):
    require(datetime.now(credit.TW).date()>date.fromisoformat(DAY),"TP_SBL_TIME_GATE")
    roster=roster_from_archive(root,secret)
    require(len(roster)==1429 and sum(m=="tpex" for m in roster.values())==528,"TP_SBL_ROSTER")
    c,t,audit=prior(root,roster)
    folder=root/(out.stem+"-sources")
    folder.mkdir(exist_ok=False)
    report={"status":"V82_TPEX_SBL_SOURCE_BLOCKED","report_date":DAY,"source_roster_date":"2026-12-01",
            "source_url":URL,"params":PARAMS,"http_request_attempts":1,**audit,
            "twse_candidate_rows_replayed":len(t),"tpex_candidate_rows":0,
            "source_date_must_match":True,"units_independently_verified":False,
            "no_automatic_unit_conversion":True,"target_day_roster_verified":False,
            "historical_five_year_coverage_verified":False,"historical_publication_time_verified":False,
            "independent_time_verified":False,"approved_training_rows":0,"model_fit_runs":0,
            "actual_predictions_issued":0,"model_release":"BLOCKED","trade_authorized":False,
            "production_neon_writes":0,"line_messages_sent":0}
    rows=[]
    try:
        raw=fetch()
        stamp=datetime.now(timezone.utc).isoformat()
        p=folder/"source.csv"
        with p.open("xb") as f:
            f.write(raw)
        require(read_bounded(p,credit.MAX)==raw,"TP_SBL_SOURCE_READBACK")
        report.update(captured_at_utc=stamp,source_sha256=hashlib.sha256(raw).hexdigest(),source_bytes=len(raw))
        header=next(csv.reader(io.StringIO(decode(raw)),strict=True),[])
        report["source_header"]=[x[:120] for x in header[:60]]
        rows,meta=parse(raw,roster)
        report.update(meta,tpex_candidate_rows=len(rows),
                      tpex_credit_sbl_balance_comparison=compare(c["tpex"],rows))
        require(bool(rows),"TP_SBL_NO_CANDIDATES")
        report["status"]="V82_TPEX_SBL_CANDIDATES_COMPLETE"
    except (ValueError,KeyError,TypeError,OSError,csv.Error) as e:
        report.update(error_type=type(e).__name__,error_code=str(e) if re.fullmatch(r"[A-Z0-9_]+",str(e)) else "SOURCE_OR_SCHEMA_REVIEW")
    obj={"schema":"V82_TPEX_SBL_CANDIDATES_V1","sealed_at_utc":datetime.now(timezone.utc).isoformat(),
         "fields":list(sbl.FACTORS),"rows":rows,"report":report.copy(),"research_only":True}
    k=hmac.digest(secret,b"V82 TPEx SBL candidates v1","sha256")
    sha=seal(out,k,obj)
    meta=file_meta(root,out,MAX_STATE+100)
    require(meta["sha256"]==sha and open_state(read_bounded(out,MAX_STATE+100),k)==obj,"TP_SBL_READBACK")
    report.update(archive=meta,combined_sbl_candidate_rows=len(t)+len(rows),
                  combined_sbl_roster_rows=len(roster),factor_names=list(sbl.FACTORS),
                  combined_sbl_factor_numeric_counts={f:sum(r["values"][i] is not None for r in t+rows)
                                                    for i,f in enumerate(sbl.FACTORS)})
    with (folder/"report.json").open("x",encoding="utf-8") as f:
        json.dump(report,f,ensure_ascii=False,indent=2,allow_nan=False)
    return report

def main():
    p=argparse.ArgumentParser(description=__doc__)
    for n in ("root","vault","output"):
        p.add_argument("--"+n,type=Path,required=True)
    p.add_argument("--retrieve-one",action="store_true",required=True)
    a=p.parse_args()
    root,out=a.root.absolute(),a.output.absolute()
    require(out.parent==root and out.suffix==".v51seed" and not out.exists() and not out.is_symlink()
            and not any(_is_reparse(x) or not x.is_dir() or (x/".git").exists() for x in (root,*root.parents)),"PRIVATE_OUTPUT")
    from scripts.twse_archive_key_vault import load_archive_key_hex
    secret=secret_from_key(load_archive_key_hex(a.vault))
    try:
        result=run(root,secret,out)
    finally:
        del secret
    print(json.dumps(result,ensure_ascii=False,indent=2,allow_nan=False))
    if result["status"]!="V82_TPEX_SBL_CANDIDATES_COMPLETE":
        raise SystemExit(2)

if __name__=="__main__":
    main()
