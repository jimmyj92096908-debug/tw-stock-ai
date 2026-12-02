"""Five reference-session TWSE credit/SBL history pilot. No model admission.
Freeze dates using the verified calendar; preserve original bytes and receipt.
Stop on first source/schema failure; no automatic retries or date substitution.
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
from scripts import v80_credit_source_candidates as credit
from scripts import v81_sbl_source_candidates as sbl
from scripts import v82_tpex_sbl_candidates as tp
from scripts import v83_credit_balance_reconciliation as audit
from scripts.v51_issuer_depth import load_frozen_calendar
from scripts.v51_tdcc_probe import roster_from_archive
from scripts.v51_continuation_seed import _is_reparse,read_bounded,secret_from_key
from scripts.v51_next_lagged_chip import seal,open_state,MAX_STATE
from scripts.v51_daily_bundle import file_meta
from scripts.v67_validation_research_bounds import require

DATES=("2026-11-23","2026-11-24","2026-11-25","2026-11-26","2026-11-27")
KINDS=("credit","sbl")
FIELDS=credit.FACTORS+sbl.FACTORS
V83="v83-credit-reconciliation-20261203-045927-449.v51seed"
V83_SHA="2ec1102096aedfe4ad1b579882af3487fd94d903b27eb3e617973c3fce952298"

def job(kind,d):
    require(kind in KINDS and date.fromisoformat(d).isoformat()==d,"JOB")
    if kind=="credit":
        url,p=credit.JOBS["twse"]
    else:
        url,p=sbl.URL,sbl.PARAMS
    return url,{**p,"date":d.replace("-","")}

def details(kind,raw,d):
    require(isinstance(raw,bytes) and 0<len(raw)<=credit.MAX,"INPUT")
    obj=json.loads(raw.decode("utf-8-sig"))
    require(isinstance(obj,dict) and obj.get("stat")=="OK","SOURCE_STATUS")
    require(obj.get("date")==d.replace("-",""),"SOURCE_DATE")
    if kind=="credit":
        tables=obj.get("tables",[])
        require(isinstance(tables,list) and len(tables)<=20,"CREDIT_TABLES")
        found=[]
        for t in [obj,*tables]:
            require(isinstance(t,dict),"CREDIT_TABLE")
            f=t.get("fields")
            if isinstance(f,list) and tuple(f[:14])==credit.TW_FIELDS:
                require(len(f) in (14,16) and (len(f)==14 or tuple(f[14:])==("資券互抵","註記")),"CREDIT_TAIL")
                found.append(t)
        require(len(found)==1,"CREDIT_SCHEMA")
        table=found[0]
    elif kind=="sbl":
        require(isinstance(obj.get("fields"),list) and tuple(obj["fields"]) in (sbl.FIELDS,sbl.PREFIXED),"SBL_SCHEMA")
        table=obj
    else:
        raise ValueError("KIND")
    rows=table.get("data")
    require(isinstance(rows,list) and 100<=len(rows)<=6000,"SOURCE_ROWS")
    require(all(isinstance(r,list) and len(r)==len(table["fields"]) and isinstance(r[0],str) for r in rows),"SOURCE_WIDTH")
    return rows

def credit_row(row,d):
    mp,mbuy,msell,mredeem,mb,sp,ssell,sbuy,sredeem,sb,offset=audit.components("twse",row)
    ml,sl=credit.integer(row[7]),credit.integer(row[13])
    ms=audit.reconcile(mp,mbuy,msell,mredeem,mb,offset)
    ss=audit.reconcile(sp,ssell,sbuy,sredeem,sb,offset)
    # Keep the same prior candidate semantics; direct arithmetic must match for changes.
    first=[credit.ratio(mb,ml),credit.ratio(sb,sl),credit.ratio(sb,mb)]
    eligible=any(x is not None for x in first+[credit.ratio(mb,mp,True),credit.ratio(sb,sp,True)])
    if not eligible:
        first=[None]*3
    return {"market":"twse","stock_id":row[0].strip(),"report_date":d,
            "values":first+[credit.ratio(mb,mp,True) if ms in ("DIRECT_MATCH","BOTH_MATCH_ZERO_OFFSET") else None,
                            credit.ratio(sb,sp,True) if ss in ("DIRECT_MATCH","BOTH_MATCH_ZERO_OFFSET") else None],
            "previous_margin":mp,"current_margin":mb,"previous_short":sp,"current_short":sb,
            "margin_arithmetic":ms,"short_arithmetic":ss}

def parse(kind,raw,d,roster):
    rows=details(kind,raw,d)
    seen=set()
    result=[]
    blocked=Counter()
    for row in rows:
        sid=row[0].strip()
        if roster.get(sid)!="twse":
            continue
        require(sid not in seen and sid not in ("1589","1808"),"SOURCE_IDENTITY")
        seen.add(sid)
        try:
            c=credit_row(row,d) if kind=="credit" else {**sbl.candidate(row),"report_date":d}
            result.append(c)
        except ValueError as e:
            blocked[str(e)]+=1
    n=sum(m=="twse" for m in roster.values())
    blocked["NO_SOURCE_ROW"]+=n-len(seen)
    require(len(result)+sum(blocked.values())==n,"CONSERVATION")
    fields=credit.FACTORS if kind=="credit" else sbl.FACTORS
    summary={"source_rows":len(rows),"matched":len(seen),"reviewed":len(result),"blocked":dict(blocked),
             "candidate_rows":sum(any(v is not None for v in r["values"]) for r in result),
             "numeric_counts":{f:sum(r["values"][i] is not None for r in result) for i,f in enumerate(fields)}}
    if kind=="credit":
        for k in ("margin_arithmetic","short_arithmetic"):
            summary[k]=dict(Counter(r[k] for r in result))
    return sorted(result,key=lambda r:r["stock_id"]),summary

def continuity(old,new,kind,roster):
    by1={r["stock_id"]:r for r in old}
    by2={r["stock_id"]:r for r in new}
    require(len(by1)==len(old) and len(by2)==len(new),"CONTINUITY_DUPLICATE")
    pairs=(("current_margin","previous_margin"),("current_short","previous_short")) if kind=="credit" else (("balance","previous"),)
    out={}
    for a,b in pairs:
        c=Counter()
        for sid,m in roster.items():
            if m!="twse":
                continue
            x=by1.get(sid,{}).get(a)
            y=by2.get(sid,{}).get(b)
            c["MISSING_ENDPOINT" if x is None or y is None else "MATCH" if x==y else "DIFFERENT"]+=1
        out[a]=dict(c)
    return out

def crosscheck(c,s):
    # Only compare same-date, same-stock raw balances, not a unit admission.
    by={r["stock_id"]:r["current_short"] for r in c}
    count=Counter()
    for r in s:
        a,b=by.get(r["stock_id"]),r["margin_short_balance"]
        if a is None or b is None:
            k="MISSING_ENDPOINT"
        elif a==b==0:
            k="BOTH_ZERO"
        elif a>0 and b==1000*a:
            k="SBL_1000_TIMES_CREDIT"
        else:
            k="OTHER_DIFFERENCE"
        count[k]+=1
    return dict(count)

def baseline(root,secret,roster):
    # Replay the known Dec 2 evidence before the first historical request.
    p=root/V83
    meta=file_meta(root,p,MAX_STATE+100)
    require(meta["sha256"]==V83_SHA,"V83_PIN")
    raw=read_bounded(p,MAX_STATE+100)
    require(hashlib.sha256(raw).hexdigest()==V83_SHA,"V83_RAW_PIN")
    old=open_state(raw,hmac.digest(secret,b"V83 credit reconciliation candidates v1","sha256"))
    require(old["schema"]=="V83_CREDIT_BALANCE_CANDIDATES_V1" and old["report"]["approved_training_rows"]==0,"V83_SCOPE")
    c,cm=parse("credit",tp.pinned(root,tp.V80+"-sources","twse.json",tp.PINS["twse"]),credit.DAY,roster)
    s,sm=parse("sbl",tp.pinned(root,tp.V81+"-sources","source.json",tp.SBL_PIN),credit.DAY,roster)
    b={r["stock_id"]:r for r in old["rows"] if r["market"]=="twse"}
    require(len(c)==len(b)==897 and all(r["values"]==b[r["stock_id"]]["values"] for r in c),"V83_VALUE_PARITY")
    prior,pm=sbl.parse(tp.pinned(root,tp.V81+"-sources","source.json",tp.SBL_PIN),roster)
    require([r for r in s if any(v is not None for v in r["values"])]==prior and len(prior)==864,"V81_VALUE_PARITY")
    return {"credit_rows":len(c),"sbl_candidate_rows":sm["candidate_rows"],"factor_value_parity":True}

def fetch(kind,d):
    import requests
    url,params=job(kind,d)
    with requests.get(url,params=params,headers={"User-Agent":"TaiwanStockResearch/1.0","Accept":"application/json"},
                      timeout=(15,60),allow_redirects=False,stream=True) as response:
        require(response.status_code==200,"HTTP_STATUS_"+str(response.status_code))
        raw=bytearray()
        for chunk in response.iter_content(65536):
            raw.extend(chunk)
            require(len(raw)<=credit.MAX,"SOURCE_LIMIT")
    require(bool(raw),"EMPTY_SOURCE")
    return bytes(raw)

def write_json(path,obj):
    with path.open("x",encoding="utf-8") as f:
        json.dump(obj,f,ensure_ascii=False,indent=2,allow_nan=False)

def run(root,supplement,secret,out):
    cal=load_frozen_calendar(root,supplement)
    require(tuple(cal[-5:])==DATES,"CALENDAR_PILOT_DATES")
    require(datetime.now(credit.TW).date()>date.fromisoformat(DATES[-1]),"TIME_GATE")
    roster=roster_from_archive(root,secret)
    require(len(roster)==1429 and sum(m=="twse" for m in roster.values())==901,"ROSTER")
    proof=baseline(root,secret,roster)
    folder=root/(out.stem+"-sources")
    folder.mkdir(exist_ok=False)
    saved={}
    receipts=[]
    attempts=0
    failure=None
    for d in DATES:
        for kind in KINDS:
            if attempts:
                time.sleep(5)
            attempts+=1
            url,params=job(kind,d)
            receipt={"date":d,"kind":kind,"url":url,"params":params}
            try:
                raw=fetch(kind,d)
                stamp=datetime.now(timezone.utc).isoformat()
                p=folder/(d+"-"+kind+".json")
                with p.open("xb") as f:
                    f.write(raw)
                require(read_bounded(p,credit.MAX)==raw,"RAW_READBACK")
                receipt.update(captured_at_utc=stamp,sha256=hashlib.sha256(raw).hexdigest(),bytes=len(raw))
                rows,stats=parse(kind,raw,d,roster)
                require(stats["candidate_rows"]>0,"NO_CANDIDATES")
                saved[d,kind]=rows
                receipt.update(status="PARSED",**stats)
            except Exception as e:
                receipt.update(status="BLOCKED",error_type=type(e).__name__,
                               error_code=str(e) if re.fullmatch(r"[A-Z0-9_]+",str(e)) else "SOURCE_REVIEW")
                failure={"date":d,"kind":kind,"error_code":receipt["error_code"]}
            write_json(folder/(d+"-"+kind+".receipt.json"),receipt)
            receipts.append(receipt)
            print(d,kind,receipt["status"],flush=True)
            if failure:
                break
        if failure:
            break
    links=[]
    for d,e in zip(DATES,DATES[1:]):
        for kind in KINDS:
            if (d,kind) in saved and (e,kind) in saved:
                links.append({"from":d,"to":e,"kind":kind,"counts":continuity(saved[d,kind],saved[e,kind],kind,roster)})
    cross={d:crosscheck(saved[d,"credit"],saved[d,"sbl"]) for d in DATES if (d,"credit") in saved and (d,"sbl") in saved}
    complete=sum((d,"credit") in saved and (d,"sbl") in saved for d in DATES)
    report={"status":"V84_TWSE_CREDIT_SBL_HISTORY_PILOT_COMPLETE" if complete==5 else "V84_HISTORY_PILOT_PARTIAL_BLOCKED",
            "dates":list(DATES),"roster_rows":901,"source_roster_date":"2026-12-01",
            "target_dates_roster_verified":False,"baseline":proof,"http_request_attempts":attempts,
            "complete_source_pairs":complete,"source_receipts":receipts,"first_failure":failure,
            "adjacent_reference_session_checks":links,"credit_sbl_same_date_comparison":cross,
            "historical_five_year_coverage_verified":False,"historical_publication_time_verified":False,
            "independent_time_verified":False,"units_independently_verified":False,
            "no_automatic_unit_conversion":True,"no_missing_imputation":True,"no_automatic_retries":True,
            "tpex_history_pending":True,"approved_training_rows":0,"approved_total_return_rows":0,
            "model_fit_runs":0,"actual_predictions_issued":0,"model_release":"BLOCKED","trade_authorized":False,
            "production_neon_writes":0,"line_messages_sent":0}
    obj={"schema":"V84_TWSE_HISTORY_PILOT_V1","sealed_at_utc":datetime.now(timezone.utc).isoformat(),
         "research_only":True,"report":report,"batches":[{"date":d,"kind":k,"rows":v} for (d,k),v in saved.items()]}
    key=hmac.digest(secret,b"V84 TWSE credit SBL pilot v1","sha256")
    sha=seal(out,key,obj)
    meta=file_meta(root,out,MAX_STATE+100)
    require(meta["sha256"]==sha and open_state(read_bounded(out,MAX_STATE+100),key)==obj,"ARCHIVE_READBACK")
    report={**report,"archive":meta}
    write_json(folder/"report.json",report)
    return report

def main():
    p=argparse.ArgumentParser(description=__doc__)
    for n in ("root","calendar-supplement","vault","output"):
        p.add_argument("--"+n,type=Path,required=True)
    p.add_argument("--retrieve-ten",action="store_true",required=True)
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
    if result["status"]!="V84_TWSE_CREDIT_SBL_HISTORY_PILOT_COMPLETE":
        raise SystemExit(2)

if __name__=="__main__":
    main()
