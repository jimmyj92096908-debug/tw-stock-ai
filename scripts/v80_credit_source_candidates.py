"""Bounded Dec 2 credit-source capture and candidate ratios; no DB or prediction.
Official margin short selling is not securities borrowing/lending.
The frozen Dec 1 roster is only a research comparison denominator.
"""
import argparse
from collections import Counter
from datetime import date,datetime,timezone,timedelta
from decimal import Decimal
import hashlib
import hmac
import json
from pathlib import Path
import re
from scripts.v51_tdcc_probe import roster_from_archive
from scripts.v51_continuation_seed import _is_reparse,read_bounded,secret_from_key
from scripts.v51_next_lagged_chip import seal,open_state,MAX_STATE
from scripts.v51_daily_bundle import file_meta
from scripts.v67_validation_research_bounds import require

DAY="2026-12-02"
TW=timezone(timedelta(hours=8))
MAX=8*1024*1024
JOBS={
 "twse":("https://www.twse.com.tw/rwd/zh/marginTrading/MI_MARGN",
         {"date":"20261202","selectType":"STOCK","response":"json"}),
 "tpex":("https://www.tpex.org.tw/openapi/v1/tpex_mainboard_margin_balance",{})}
TW_FIELDS=("代號","名稱","買進","賣出","現金償還","前日餘額","今日餘額","次一營業日限額",
           "買進","賣出","現券償還","前日餘額","今日餘額","次一營業日限額")
FACTORS=("margin_balance_over_next_limit","short_balance_over_next_limit","short_over_margin",
         "margin_balance_change_over_previous","short_balance_change_over_previous")

def integer(v):
    # Missing data remains unknown; never map a dash or empty cell to zero.
    if v is None or (isinstance(v,str) and v.strip() in ("","-","--","—")):
        return None
    require(type(v) in (str,int),"CREDIT_NUMERIC")
    s=str(v).strip()
    require(bool(re.fullmatch(r"(?:[0-9]+|[0-9]{1,3}(?:,[0-9]{3})+)",s)),"CREDIT_NUMERIC")
    n=int(s.replace(",",""))
    require(n<=10**14,"CREDIT_RANGE")
    return n

def day(v):
    require(isinstance(v,str),"CREDIT_DATE")
    s=v.strip()
    if re.fullmatch(r"[0-9]{7}",s):
        s=f"{int(s[:3])+1911}-{s[3:5]}-{s[5:]}"
    elif re.fullmatch(r"[0-9]{8}",s):
        s=f"{s[:4]}-{s[4:6]}-{s[6:]}"
    require(date.fromisoformat(s).isoformat()==s==DAY,"CREDIT_DATE")
    return s

def ratio(n,d,change=False):
    if n is None or d is None or d==0:
        return None
    value=(Decimal(n-d if change else n)/Decimal(d)).quantize(Decimal(".00000001"))
    return format(value.copy_abs() if value.is_zero() else value,".8f")

def candidate(m,s,mb,sb,ml,sl,mp=None,sp=None):
    return {"market":m,"stock_id":s,"report_date":DAY,
            "reported_balances":{"margin":mb,"short":sb,"margin_next_limit":ml,"short_next_limit":sl,
                                  "margin_previous":mp,"short_previous":sp},
            "values":[ratio(mb,ml),ratio(sb,sl),ratio(sb,mb),ratio(mb,mp,True),ratio(sb,sp,True)]}

def alias(row,keys):
    vals=[integer(row[k]) for k in keys if k in row]
    require(len(set(v for v in vals if v is not None))<=1,"CREDIT_ALIAS_CONFLICT")
    return next((v for v in vals if v is not None),None)

def parse(m,raw,roster):
    require(m in JOBS and isinstance(raw,bytes) and 0<len(raw)<=MAX,"CREDIT_INPUT")
    obj=json.loads(raw.decode("utf-8-sig"))
    if m=="twse":
        require(isinstance(obj,dict) and obj.get("stat")=="OK","TWSE_STATUS")
        day(obj.get("date"))
        tables=obj.get("tables",[])
        require(isinstance(tables,list) and len(tables)<=20,"TWSE_TABLES")
        matches=[]
        for t in [obj,*tables]:
            require(isinstance(t,dict),"TWSE_TABLE")
            f=t.get("fields")
            if isinstance(f,list) and tuple(f[:14])==TW_FIELDS:
                require(len(f) in (14,16) and (len(f)==14 or tuple(f[14:])==("資券互抵","註記")),"TWSE_TAIL")
                matches.append((f,t.get("data")))
        require(len(matches)==1,"TWSE_SCHEMA")
        fields,rows=matches[0]
    else:
        rows=obj
        fields=None
    require(isinstance(rows,list) and 0<len(rows)<=6000,"CREDIT_ROWS")
    require(len(rows)>=100,"CREDIT_MINIMUM_SOURCE_ROWS")
    seen=set()
    accepted=[]
    blocked=Counter()
    for row in rows:
        if m=="twse":
            require(isinstance(row,list) and len(row)==len(fields),"TWSE_WIDTH")
            s=str(row[0]).strip()
        else:
            require(isinstance(row,dict),"TPEX_ROW")
            day(row.get("Date"))
            s=str(row.get("SecuritiesCompanyCode","")).strip()
            require(bool(s),"TPEX_CODE")
        if roster.get(s)!=m:
            continue
        require(s not in seen and s not in ("1589","1808"),"CREDIT_DUPLICATE_OR_EXCLUDED")
        seen.add(s)
        try:
            if m=="twse":
                c=candidate(m,s,*[integer(row[i]) for i in (6,12,7,13,5,11)])
            else:
                require(all(k in row for k in ("MarginPurchaseBalance","ShortSaleBalance")),"TPEX_BALANCE_SCHEMA")
                c=candidate(m,s,integer(row["MarginPurchaseBalance"]),integer(row["ShortSaleBalance"]),
                    alias(row,("MarginPurchaseLimit","MarginPurchaseQuota")),
                    alias(row,("ShortSaleLimit","ShortSaleQuota")))
            if all(v is None for v in c["values"]):
                blocked["NO_NUMERIC_FACTOR"]+=1
            else:
                accepted.append(c)
        except ValueError as e:
            blocked[str(e)]+=1
    n=sum(v==m for v in roster.values())
    blocked["NO_SOURCE_ROW"]+=n-len(seen)
    require(len(accepted)+sum(blocked.values())==n,"CREDIT_CONSERVATION")
    counts={k:sum(c["values"][j] is not None for c in accepted) for j,k in enumerate(FACTORS)}
    return sorted(accepted,key=lambda r:r["stock_id"]),{"source_rows":len(rows),"roster_rows":n,
        "matched_source_rows":len(seen),"candidate_rows":len(accepted),"factor_numeric_counts":counts,
        "blocked_counts":dict(blocked)}

def fetch(m):
    import requests
    url,params=JOBS[m]
    with requests.get(url,params=params,headers={"User-Agent":"TaiwanStockResearch/1.0","Accept":"application/json"},
                      timeout=(15,60),allow_redirects=False,stream=True) as r:
        require(r.status_code==200,"HTTP_STATUS_"+str(r.status_code))
        out=bytearray()
        for chunk in r.iter_content(65536):
            out.extend(chunk)
            require(len(out)<=MAX,"CREDIT_RESPONSE_LIMIT")
    require(bool(out),"CREDIT_EMPTY")
    return bytes(out)

def run(root,secret,out):
    require(datetime.now(TW).date()>=date.fromisoformat(DAY)+timedelta(days=1),"CREDIT_TIME_GATE")
    roster=roster_from_archive(root,secret)
    require(len(roster)==1429 and not {"1589","1808"}&set(roster),"ROSTER")
    folder=root/(out.stem+"-sources")
    folder.mkdir(exist_ok=False)
    receipts={}
    rows=[]
    attempts=0
    for m in JOBS:
        attempts+=1
        try:
            raw=fetch(m)
            stamp=datetime.now(timezone.utc).isoformat()
            path=folder/(m+".json")
            with path.open("xb") as f:
                f.write(raw)
            sha=hashlib.sha256(raw).hexdigest()
            require(read_bounded(path,MAX)==raw,"SOURCE_READBACK")
            receipt={"url":JOBS[m][0],"params":JOBS[m][1],"captured_at_utc":stamp,
                     "sha256":sha,"bytes":len(raw)}
            receipts[m]={"status":"RAW_CAPTURED",**receipt}
            a,meta=parse(m,raw,roster)
            rows.extend(a)
            receipts[m].update(status="CANDIDATE_SOURCE_PARSED",**meta)
        except Exception as e:
            receipts.setdefault(m,{}).update(status="BLOCKED",error_type=type(e).__name__,
                error_code=str(e) if isinstance(e,ValueError) and re.fullmatch(r"[A-Z0-9_]+",str(e)) else "SOURCE_OR_SCHEMA_REVIEW")
    require(len({(r["market"],r["stock_id"]) for r in rows})==len(rows),"CANDIDATE_IDENTITY")
    obj={"schema":"V80_CREDIT_CANDIDATES_V1","report_date":DAY,
         "local_sealed_at_utc":datetime.now(timezone.utc).isoformat(),"source_roster_date":"2026-12-01",
         "source_receipts":receipts,"fields":list(FACTORS),"rows":rows,
         "historical_publication_time_verified":False,"independent_time_verified":False,
         "research_only":True,"approved_training_rows":0,"model_release":"BLOCKED","trade_authorized":False}
    k=hmac.digest(secret,b"V80 credit source candidates v1","sha256")
    sha=seal(out,k,obj)
    meta=file_meta(root,out,MAX_STATE+100)
    require(meta["sha256"]==sha and open_state(read_bounded(out,MAX_STATE+100),k)==obj,"ARCHIVE_READBACK")
    result={"status":"V80_CREDIT_CANDIDATE_CAPTURE_COMPLETE" if all(v["status"]=="CANDIDATE_SOURCE_PARSED" for v in receipts.values())
            else "V80_CREDIT_SOURCE_CAPTURE_PARTIAL_BLOCKED",
            "archive":meta,"source_receipts":receipts,"report_date":DAY,
            "candidate_rows":len(rows),"roster_rows":len(roster),"factor_names":list(FACTORS),
            "factor_numeric_counts":{f:sum(r["values"][i] is not None for r in rows) for i,f in enumerate(FACTORS)},
            "same_source_unit_ratios_only":True,"quota_not_same_day_utilization":True,
            "arithmetic_reconciliation_verified":False,"unit_independently_verified":False,
            "tpex_previous_balance_mapping_pending":True,"securities_lending_captured":False,
            "historical_five_year_coverage_verified":False,"historical_publication_time_verified":False,
            "independent_time_verified":False,"target_day_roster_verified":False,
            "actual_predictions_issued":0,"approved_training_rows":0,"model_fit_runs":0,
            "model_release":"BLOCKED","trade_authorized":False,"http_request_attempts":attempts,
            "production_neon_writes":0,"line_messages_sent":0}
    with (folder/"report.json").open("x",encoding="utf-8") as f:
        json.dump(result,f,ensure_ascii=False,indent=2,allow_nan=False)
    return result

def main():
    p=argparse.ArgumentParser(description=__doc__)
    for n in ("root","vault","output"):
        p.add_argument("--"+n,type=Path,required=True)
    p.add_argument("--retrieve-two",action="store_true",required=True)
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
    if result["status"]!="V80_CREDIT_CANDIDATE_CAPTURE_COMPLETE":
        raise SystemExit(2)

if __name__=="__main__":
    main()
