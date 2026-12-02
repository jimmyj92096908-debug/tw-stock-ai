"""Single free TWSE lending-sale balance probe; research only, no orders.
The official balance identity is previous + sold - returned + adjustment.
A borrowing-sale balance is not the total securities lending balance.
"""
import argparse
from collections import Counter
from datetime import date,datetime,timezone
import hashlib
import hmac
import json
from pathlib import Path
import re
from scripts.v80_credit_source_candidates import DAY,TW,MAX,integer,ratio
from scripts.v51_tdcc_probe import roster_from_archive
from scripts.v51_continuation_seed import _is_reparse,read_bounded,secret_from_key
from scripts.v51_next_lagged_chip import seal,open_state,MAX_STATE
from scripts.v51_daily_bundle import file_meta
from scripts.v67_validation_research_bounds import require

URL="https://www.twse.com.tw/exchangeReport/TWT93U"
PARAMS={"date":"20261202","response":"json"}
FIELDS=("代號","名稱","前日餘額","賣出","買進","現券","今日餘額","次一營業日限額",
        "前日餘額","當日賣出","當日還券","當日調整","當日餘額","次一營業日可限額","備註")
PREFIXED=("股票代號","股票名稱","融券前日餘額","融券賣出","融券買進","融券現券",
          "融券今日餘額","融券次一營業日限額","借券賣出前日餘額","借券賣出當日賣出",
          "借券賣出當日還券","借券賣出當日調整","借券賣出當日餘額","借券賣出次一營業日可限額","備註")
FACTORS=("sbl_sale_balance_daily_change","sbl_sales_over_previous_balance",
         "sbl_returns_over_previous_balance","sbl_sale_share_of_combined_short_balance")

def signed(v):
    if isinstance(v,str) and v.strip().startswith("-") and v.strip() not in ("-","--"):
        n=integer(v.strip()[1:])
        require(n is not None,"SBL_ADJUSTMENT")
        return -n
    if type(v) is int and v<0:
        return -integer(-v)
    return integer(v)

def candidate(row):
    prev,sold,returned,adj,bal=[integer(row[i]) if i!=11 else signed(row[i]) for i in range(8,13)]
    require(all(x is not None for x in (prev,sold,returned,adj,bal)),"SBL_MISSING_BALANCE")
    require(prev+sold-returned+adj==bal,"SBL_BALANCE_RECONCILIATION")
    short=integer(row[6])
    return {"market":"twse","stock_id":row[0].strip(),"report_date":DAY,
            "previous":prev,"sold":sold,"returned":returned,"adjustment":adj,"balance":bal,
            "margin_short_balance":short,
            "values":[ratio(bal,prev,True),ratio(sold,prev),ratio(returned,prev),
                      ratio(bal,bal+short) if short is not None else None]}

def parse(raw,roster):
    require(isinstance(raw,bytes) and 0<len(raw)<=MAX,"SBL_INPUT")
    obj=json.loads(raw.decode("utf-8-sig"))
    require(isinstance(obj,dict) and obj.get("stat")=="OK","SBL_STATUS")
    require(obj.get("date")==PARAMS["date"],"SBL_DATE")
    fields=obj.get("fields")
    require(isinstance(fields,list) and tuple(fields) in (FIELDS,PREFIXED),"SBL_SCHEMA")
    rows=obj.get("data")
    require(isinstance(rows,list) and 100<=len(rows)<=6000,"SBL_ROWS")
    seen=set()
    blocked=Counter()
    accepted=[]
    for row in rows:
        require(isinstance(row,list) and len(row)==len(fields) and isinstance(row[0],str),"SBL_WIDTH")
        s=row[0].strip()
        if roster.get(s)!="twse":
            continue
        require(s not in seen and s not in ("1589","1808"),"SBL_DUPLICATE_OR_EXCLUDED")
        seen.add(s)
        try:
            c=candidate(row)
            if all(x is None for x in c["values"]):
                blocked["NO_NUMERIC_FACTOR"]+=1
            else:
                accepted.append(c)
        except ValueError as e:
            blocked[str(e)]+=1
    n=sum(m=="twse" for m in roster.values())
    blocked["NO_SOURCE_ROW"]+=n-len(seen)
    require(len(accepted)+sum(blocked.values())==n,"SBL_CONSERVATION")
    return sorted(accepted,key=lambda r:r["stock_id"]),{"source_rows":len(rows),"twse_roster_rows":n,
        "matched_source_rows":len(seen),"candidate_rows":len(accepted),"blocked_counts":dict(blocked),
        "factor_numeric_counts":{f:sum(r["values"][j] is not None for r in accepted) for j,f in enumerate(FACTORS)}}

def fetch():
    import requests
    with requests.get(URL,params=PARAMS,headers={"User-Agent":"TaiwanStockResearch/1.0","Accept":"application/json"},
                      timeout=(15,60),allow_redirects=False,stream=True) as r:
        require(r.status_code==200,"SBL_HTTP_"+str(r.status_code))
        out=bytearray()
        for chunk in r.iter_content(65536):
            out.extend(chunk)
            require(len(out)<=MAX,"SBL_RESPONSE_LIMIT")
    require(bool(out),"SBL_EMPTY")
    return bytes(out)

def run(root,secret,out):
    require(datetime.now(TW).date()>date.fromisoformat(DAY),"SBL_TIME_GATE")
    roster=roster_from_archive(root,secret)
    require(len(roster)==1429 and sum(m=="twse" for m in roster.values())==901,"SBL_ROSTER")
    folder=root/(out.stem+"-sources")
    folder.mkdir(exist_ok=False)
    report={"status":"V81_SBL_SOURCE_BLOCKED","report_date":DAY,"source_roster_date":"2026-12-01",
            "source_url":URL,"params":PARAMS,"http_request_attempts":1,"tpex_pending":True,
            "historical_publication_time_verified":False,"historical_five_year_coverage_verified":False,
            "independent_time_verified":False,"approved_training_rows":0,"model_fit_runs":0,
            "model_release":"BLOCKED","trade_authorized":False,"production_neon_writes":0,"line_messages_sent":0}
    rows=[]
    try:
        raw=fetch()
        stamp=datetime.now(timezone.utc).isoformat()
        path=folder/"source.json"
        with path.open("xb") as f:
            f.write(raw)
        require(read_bounded(path,MAX)==raw,"SBL_SOURCE_READBACK")
        report.update(captured_at_utc=stamp,source_sha256=hashlib.sha256(raw).hexdigest(),source_bytes=len(raw))
        # Shape evidence even if the strict parser refuses the response.
        obj=json.loads(raw.decode("utf-8-sig"))
        if isinstance(obj,dict):
            report["source_shape"]={"keys":sorted(obj)[:40],
                "fields":[str(f)[:100] for f in obj.get("fields",[])[:40]] if isinstance(obj.get("fields"),list) else None,
                "date":str(obj.get("date"))[:40],"stat":str(obj.get("stat"))[:80]}
        rows,meta=parse(raw,roster)
        report.update(meta)
        require(bool(rows),"SBL_NO_CANDIDATES")
        report["status"]="V81_TWSE_SBL_CANDIDATES_COMPLETE"
    except (ValueError,KeyError,TypeError,OSError) as e:
        report.update(error_type=type(e).__name__,error_code=str(e) if re.fullmatch(r"[A-Z0-9_]+",str(e)) else "SOURCE_OR_SCHEMA_REVIEW")
    obj={"schema":"V81_TWSE_SBL_CANDIDATES_V1","sealed_at_utc":datetime.now(timezone.utc).isoformat(),
         "fields":list(FACTORS),"rows":rows,"report":report.copy(),"research_only":True}
    k=hmac.digest(secret,b"V81 TWSE SBL candidates v1","sha256")
    sha=seal(out,k,obj)
    meta=file_meta(root,out,MAX_STATE+100)
    require(meta["sha256"]==sha and open_state(read_bounded(out,MAX_STATE+100),k)==obj,"SBL_READBACK")
    report.update(archive=meta,factor_names=list(FACTORS),candidate_rows=len(rows),
                  balance_arithmetic_checked_for_candidates=True,units_independently_verified=False,
                  next_day_limit_not_used_as_outstanding_balance_denominator=True,
                  target_day_roster_verified=False,actual_predictions_issued=0)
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
    if result["status"]!="V81_TWSE_SBL_CANDIDATES_COMPLETE":
        raise SystemExit(2)

if __name__=="__main__":
    main()
