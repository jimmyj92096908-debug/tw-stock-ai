"""Bounded TPEx date-specific history source probe.
This stage validates date and table shape, not column semantics or factors.
No guessing positional fields, no training admission, no automatic retries.
"""
import argparse
from collections import Counter
from datetime import date,datetime,timezone
import hashlib
import hmac
import json
from pathlib import Path
import re
import time
from scripts import v84_twse_credit_sbl_history_pilot as v84
from scripts import v85_credit_continuity_diagnostics as v85
from scripts.v51_issuer_depth import load_frozen_calendar
from scripts.v51_continuation_seed import _is_reparse,read_bounded,secret_from_key
from scripts.v51_next_lagged_chip import seal,open_state,MAX_STATE
from scripts.v51_daily_bundle import file_meta
from scripts.v67_validation_research_bounds import require

DATES=("2026-12-02","2026-11-23")
KINDS=("credit","sbl")
URLS={
    "credit":"https://www.tpex.org.tw/web/stock/margin_trading/margin_balance/margin_bal_result.php",
    "sbl":"https://www.tpex.org.tw/web/stock/margin_trading/margin_sbl/margin_sbl_result.php"}
PARENT="v85-credit-continuity-20261203-124553-728.v51seed"
PIN="780acb06c11d1472e618a03ee8546cc56e964b6f66c099d63b8e2dff263f39a8"
SIZE=56205
MAX=v84.credit.MAX
PARTIAL="v86-tpex-history-source-20261203-125026-345.v51seed"
PARTIAL_SHA="644d2c03eb918a029e9b1f02306407f057d1cd5885334dc232994e16aa74e490"
CONTROL_SHA="8932a19e8023b4ad1487bd4b6f73625a0f45279b841b2d326e3b344859dbbb47"
CONTROL_SIZE=107523

def check_status(obj):
    if "stat" not in obj:
        return "ABSENT_LEGACY"
    require(isinstance(obj["stat"],str) and obj["stat"] in ("OK","ok"),"SOURCE_STATUS")
    return obj["stat"]

def cached_control(root,secret,proof):
    p=root/PARTIAL
    meta=file_meta(root,p,MAX_STATE+100)
    raw=v85.safe_read(p,MAX_STATE+100)
    require(meta["sha256"]==PARTIAL_SHA and meta["bytes"]==2425
            and len(raw)==2425 and hashlib.sha256(raw).hexdigest()==PARTIAL_SHA,"V86_PARTIAL_PIN")
    obj=open_state(raw,hmac.digest(secret,b"V86 TPEx history source pilot v1","sha256"))
    report=obj["report"]
    require(obj["schema"]=="V86_TPEX_HISTORY_SOURCE_PILOT_V1" and obj["research_only"] is True
            and report["status"]=="V86_TPEX_HISTORY_SOURCE_PILOT_PARTIAL_BLOCKED"
            and report["v85_parent"]==proof and report["http_request_attempts"]==1
            and report["date_bound_source_shapes"]==0 and len(report["source_receipts"])==1
            and report["model_release"]=="BLOCKED" and report["trade_authorized"] is False
            and report["approved_training_rows"]==report["candidate_rows"]==0,"V86_PARTIAL_SCOPE")
    receipt=report["source_receipts"][0]
    url,params=job("credit",DATES[0])
    require(receipt["requested_date"]==DATES[0] and receipt["kind"]=="credit"
            and receipt["url"]==url and receipt["params"]==params
            and receipt["status"]=="BLOCKED" and receipt["error_code"]=="SOURCE_STATUS"
            and receipt["sha256"]==CONTROL_SHA and receipt["bytes"]==CONTROL_SIZE,"CONTROL_RECEIPT")
    folder=root/(p.stem+"-sources")
    require(v85.read_json(folder/"report.json")=={**report,"archive":meta}
            and v85.read_json(folder/(DATES[0]+"-credit.receipt.json"))==receipt,"CONTROL_RECEIPT_PARITY")
    data=v85.safe_read(folder/(DATES[0]+"-credit.json"),MAX)
    require(len(data)==CONTROL_SIZE and hashlib.sha256(data).hexdigest()==CONTROL_SHA,"CONTROL_RAW_PIN")
    obj=json.loads(data.decode("utf-8-sig"))
    require(shape(obj)==receipt["source_shape"],"CONTROL_SHAPE_PARITY")
    stamp=datetime.fromisoformat(receipt["captured_at_utc"])
    require(stamp.utcoffset() is not None and stamp.astimezone(v84.credit.TW).date().isoformat()>DATES[0],"CONTROL_TIME")
    return data,receipt["captured_at_utc"]


def job(kind,d):
    require(kind in KINDS and d in DATES,"JOB_SCOPE")
    day=date.fromisoformat(d)
    return URLS[kind],{"l":"zh-tw","o":"json","d":f"{day.year-1911:03d}/{day.month:02d}/{day.day:02d}"}

def normalize_date(value):
    require(isinstance(value,str),"DATE_TYPE")
    s=value.strip()
    m=re.fullmatch(r"(\d{3,4})[-/](\d{1,2})[-/](\d{1,2})",s)
    if m:
        y,mo,d=m.groups()
    elif re.fullmatch(r"\d{7,8}",s):
        y,mo,d=s[:-4],s[-4:-2],s[-2:]
    else:
        raise ValueError("DATE_FORMAT")
    try:
        return date(int(y)+(1911 if len(y)==3 else 0),int(mo),int(d)).isoformat()
    except ValueError as exc:
        raise ValueError("DATE_FORMAT") from exc

def shape(obj):
    require(isinstance(obj,dict),"JSON_OBJECT")
    out={"keys":sorted(obj)[:80],"date_metadata":{},"tables":[]}
    scopes=[("root",obj)]
    if "tables" in obj:
        require(isinstance(obj["tables"],list) and len(obj["tables"])<=20,"TABLE_CONTAINER")
        for i,t in enumerate(obj["tables"]):
            require(isinstance(t,dict),"TABLE_OBJECT")
            scopes.append((f"tables[{i}]",t))
    for label,t in scopes:
        for k in ("reportDate","date","showDate"):
            if k in t:
                v=t[k]
                out["date_metadata"][label+"."+k]=v[:80] if isinstance(v,str) else None
        for k in ("data","aaData"):
            if k not in t:
                continue
            rows=t[k]
            require(isinstance(rows,list) and len(rows)<=6000,"ROW_CONTAINER")
            widths=Counter(len(r) if isinstance(r,list) else -1 for r in rows)
            fields=t.get("fields")
            if fields is None and label!="root":
                fields=obj.get("fields")
            header=None
            if isinstance(fields,list) and len(fields)<=100 and all(isinstance(x,str) for x in fields):
                header=[x[:120] for x in fields]
            out["tables"].append({"location":label+"."+k,"rows":len(rows),
                                  "width_counts":{str(n):c for n,c in sorted(widths.items())},
                                  "fields":header})
    return out

def validate_shape(s,d):
    dates=s["date_metadata"]
    require(bool(dates),"DATE_EVIDENCE_MISSING")
    require(all(normalize_date(v)==d for v in dates.values()),"SOURCE_DATE_MISMATCH")
    populated=[t for t in s["tables"] if t["rows"]>=100]
    require(len(populated)==1,"SOURCE_TABLE_AMBIGUOUS_OR_EMPTY")
    t=populated[0]
    require(len(t["width_counts"])==1,"ROW_WIDTH_DRIFT")
    width=int(next(iter(t["width_counts"])))
    require(14<=width<=100,"ROW_WIDTH")
    if t["fields"] is not None:
        require(len(t["fields"])==width,"HEADER_WIDTH")
    return {"date_bound":True,"table_rows":t["rows"],"table_width":width,
            "source_header_available":t["fields"] is not None,"column_mapping_approved":False}

def fetch(kind,d):
    import requests
    url,params=job(kind,d)
    with requests.get(url,params=params,headers={"User-Agent":"TaiwanStockResearch/1.0","Accept":"application/json"},
                      timeout=(15,60),allow_redirects=False,stream=True) as r:
        require(r.status_code==200,"HTTP_STATUS_"+str(r.status_code))
        raw=bytearray()
        for chunk in r.iter_content(65536):
            raw.extend(chunk)
            require(len(raw)<=MAX,"RESPONSE_LIMIT")
    require(bool(raw),"EMPTY_RESPONSE")
    return bytes(raw)

def parent(root,secret):
    p=root/PARENT
    meta=file_meta(root,p,MAX_STATE+100)
    require(meta["sha256"]==PIN and meta["bytes"]==SIZE,"V85_PIN")
    raw=v85.safe_read(p,MAX_STATE+100)
    require(len(raw)==SIZE and hashlib.sha256(raw).hexdigest()==PIN,"V85_RAW_PIN")
    obj=open_state(raw,hmac.digest(secret,b"V85 credit continuity diagnostics v1","sha256"))
    r=obj["report"]
    require(obj["schema"]=="V85_CREDIT_CONTINUITY_DIAGNOSTICS_V1" and obj["research_only"] is True
            and r["status"]=="V85_CREDIT_CONTINUITY_DIAGNOSTICS_COMPLETE"
            and r["v84_archive_sha256"]==v85.PIN and r["different_fields"]==38
            and r["missing_endpoint_fields"]==44 and r["quarantine_source_stock_days"]==111
            and r["cause_verified_count"]==0 and r["model_release"]=="BLOCKED"
            and r["trade_authorized"] is False and r["approved_training_rows"]==0
            and r["approved_total_return_rows"]==0,"V85_SCOPE")
    return {"archive_sha256":PIN,"different_fields":38,"missing_endpoint_fields":44,
            "quarantine_source_stock_days":111,"cause_verified_count":0}

def run(root,supplement,secret,out):
    cal=load_frozen_calendar(root,supplement)
    require(tuple(cal[-5:])==v84.DATES and DATES[1] in cal,"PILOT_CALENDAR")
    require(datetime.now(v84.credit.TW).date()>date.fromisoformat(DATES[0]),"TIME_GATE")
    proof=parent(root,secret)
    cached,cache_stamp=cached_control(root,secret,proof)
    folder=root/(out.stem+"-sources")
    folder.mkdir(exist_ok=False)
    receipts=[]
    attempts=0
    failure=None
    for d in DATES:
        for k in KINDS:
            reuse=(d,k)==(DATES[0],"credit")
            if not reuse:
                if attempts:
                    time.sleep(5)
                attempts+=1
            url,params=job(k,d)
            receipt={"requested_date":d,"kind":k,"url":url,"params":params}
            name=d+"-"+k
            try:
                raw=cached if reuse else fetch(k,d)
                stamp=cache_stamp if reuse else datetime.now(timezone.utc).isoformat()
                receipt["reused_pinned_capture"]=reuse
                p=folder/(name+".json")
                with p.open("xb") as f:
                    f.write(raw)
                require(read_bounded(p,MAX)==raw,"RAW_READBACK")
                receipt.update(captured_at_utc=stamp,bytes=len(raw),sha256=hashlib.sha256(raw).hexdigest())
                obj=json.loads(raw.decode("utf-8-sig"))
                receipt["source_shape"]=shape(obj)
                receipt["source_stat"]=obj.get("stat") if isinstance(obj.get("stat"),str) and len(obj["stat"])<=80 else None
                receipt["status_gate"]=check_status(obj)
                receipt.update(validate_shape(receipt["source_shape"],d))
                receipt["status"]="DATE_BOUND_SHAPE_CAPTURED"
            except Exception as e:
                receipt.update(status="BLOCKED",error_type=type(e).__name__,
                               error_code=str(e) if re.fullmatch(r"[A-Z0-9_]+",str(e)) else "SOURCE_REVIEW")
                failure={"date":d,"kind":k,"error_code":receipt["error_code"]}
            v84.write_json(folder/(name+".receipt.json"),receipt)
            receipts.append(receipt)
            print(d,k,receipt["status"],flush=True)
            if failure:
                break
        if failure:
            break
    passed=sum(r["status"]=="DATE_BOUND_SHAPE_CAPTURED" for r in receipts)
    report={"status":"V86_TPEX_HISTORY_SOURCE_PILOT_COMPLETE" if passed==4 else "V86_TPEX_HISTORY_SOURCE_PILOT_PARTIAL_BLOCKED",
            "v85_parent":proof,"dates":list(DATES),"control_date":DATES[0],"historical_reference_date":DATES[1],
            "http_request_attempts":attempts,"prior_capture_http_attempts":1,"reused_control_archive_sha256":PARTIAL_SHA,
            "date_bound_source_shapes":passed,
            "source_receipts":receipts,"first_failure":failure,
            "date_bound_shape_not_semantic_validation":True,"column_mapping_approved":False,
            "control_value_parity_verified":False,"candidate_rows":0,"factor_numeric_counts":{},
            "historical_five_year_coverage_verified":False,"historical_publication_time_verified":False,
            "independent_time_verified":False,"units_independently_verified":False,
            "target_dates_roster_verified":False,"no_automatic_retries":True,"no_missing_imputation":True,
            "approved_training_rows":0,"approved_total_return_rows":0,"actual_predictions_issued":0,
            "model_fit_runs":0,"model_release":"BLOCKED","trade_authorized":False,
            "production_neon_writes":0,"line_messages_sent":0}
    obj={"schema":"V86_TPEX_HISTORY_SOURCE_PILOT_V1","sealed_at_utc":datetime.now(timezone.utc).isoformat(),
         "research_only":True,"report":report}
    key=hmac.digest(secret,b"V86 TPEx history source pilot v1","sha256")
    sha=seal(out,key,obj)
    meta=file_meta(root,out,MAX_STATE+100)
    require(meta["sha256"]==sha and open_state(v85.safe_read(out,MAX_STATE+100),key)==obj,"ARCHIVE_READBACK")
    report={**report,"archive":meta}
    v84.write_json(folder/"report.json",report)
    return report

def main():
    p=argparse.ArgumentParser(description=__doc__)
    for n in ("root","calendar-supplement","vault","output"):
        p.add_argument("--"+n,type=Path,required=True)
    p.add_argument("--resume-three",action="store_true",required=True)
    a=p.parse_args()
    root,out=a.root.absolute(),a.output.absolute()
    require(out.parent==root and out.suffix==".v51seed" and not out.exists() and not out.is_symlink()
            and not any(_is_reparse(x) or not x.is_dir() or (x/".git").exists() for x in (root,*root.parents)),"PRIVATE_OUTPUT")
    from scripts.twse_archive_key_vault import load_archive_key_hex
    secret=secret_from_key(load_archive_key_hex(a.vault))
    try:
        result=run(root,a.calendar_supplement.absolute(),secret,out)
    finally:
        del secret
    print(json.dumps(result,ensure_ascii=False,indent=2,allow_nan=False))
    if result["status"]!="V86_TPEX_HISTORY_SOURCE_PILOT_COMPLETE":
        raise SystemExit(2)

if __name__=="__main__":
    main()
