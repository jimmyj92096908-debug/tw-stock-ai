"""Offline V107 receipt replay and exact schema diagnostics. No HTTP."""
import argparse
from collections import Counter
from datetime import date,datetime,timedelta
import json
from pathlib import Path
import re
from scripts import v107_disposition_source_pilot as p

PIN="6aec3687ac310768cb2e916db170016c7065fca88b1e31a5ccc6a2a5d65979b8"
TP_ATT_FIELDS=("編號","證券代號","證券名稱","累計","注意交易資訊","公告日期","收盤價","本益比","link")
require=p.require

def decode(raw):
    def unique(pairs):
        out={}
        for k,v in pairs:
            require(k not in out,"JSON_DUPLICATE_KEY")
            out[k]=v
        return out
    def bad(x):
        raise ValueError("NONFINITE_JSON")
    obj=json.loads(raw.decode("utf-8-sig"),object_pairs_hook=unique,parse_constant=bad)
    require(isinstance(obj,dict),"JSON_OBJECT")
    return obj

def roc(s):
    require(isinstance(s,str) and re.fullmatch(r"[0-9]{3}/[0-9]{2}/[0-9]{2}",s),"ROC_DATE")
    y,m,d=map(int,s.split("/"))
    return date(y+1911,m,d).isoformat()

def profile(obj):
    tables=obj.get("tables",[])
    require(isinstance(tables,list) and len(tables)<=20,"TABLES")
    result=[]
    for t in [obj,*tables]:
        require(isinstance(t,dict),"TABLE_OBJECT")
        if "fields" not in t and "data" not in t:
            continue
        f,rows=t.get("fields"),t.get("data")
        require(isinstance(f,list) and len(f)<=100,"FIELD_CONTAINER")
        require(isinstance(rows,list) and len(rows)<=30000,"ROW_CONTAINER")
        result.append({"title":t.get("title"),"fields":f,
            "field_types":[type(x).__name__ for x in f],
            "blank_field_indices":[i for i,x in enumerate(f) if isinstance(x,str) and not x.strip()],
            "nonstring_field_indices":[i for i,x in enumerate(f) if not isinstance(x,str)],
            "row_count":len(rows),"row_types":dict(Counter(type(x).__name__ for x in rows)),
            "row_width_counts":dict(Counter(str(len(x)) for x in rows if isinstance(x,list))),
            "first_two_rows":rows[:2],"last_row":rows[-1] if rows else None})
    return {"stat":obj.get("stat"),"top_keys":sorted(obj),"date":obj.get("date"),"tables":result}

def attention_scope(obj,start,end):
    """Exact observed TPEx attention schema only. No publication-time claim."""
    require(obj.get("stat") in ("OK","ok"),"SOURCE_STATUS")
    require(obj.get("date")==start.replace("-","")+"~"+end.replace("-",""),"DATE_ECHO")
    tables=[t for t in obj.get("tables",[]) if tuple(t.get("fields",[]))==TP_ATT_FIELDS]
    require(len(tables)==1,"ATTENTION_SCHEMA")
    table=tables[0]
    require(table.get("title")=="上櫃公布注意有價證券","ATTENTION_TITLE")
    rows=table["data"]
    days=Counter(); pairs=Counter(); numeric=0; nonstandard=0
    for row in rows:
        require(isinstance(row,list) and len(row)==len(TP_ATT_FIELDS),"ROW_WIDTH")
        d=roc(row[5]);require(start<=d<=end,"DATE_OUT_OF_WINDOW")
        require(isinstance(row[1],str) and row[1].strip()==row[1] and bool(row[1]),"SECURITY_CODE")
        require(isinstance(row[4],str) and bool(row[4].strip()),"ATTENTION_REASON")
        days[d]+=1;pairs[(d,row[1])]+=1
        if re.fullmatch(r"[1-9][0-9]{3}",row[1]) and row[1] not in ("1589","1808"):
            numeric+=1
        else:
            nonstandard+=1
    return {"rows":len(rows),"rows_by_announcement_date":dict(sorted(days.items())),
            "distinct_security_dates":len(pairs),"duplicate_security_date_rows":len(rows)-len(pairs),
            "four_digit_nonexcluded_rows_not_roster_verified":numeric,
            "other_or_excluded_rows":nonstandard,"all_observed_dates_in_requested_range":True,
            "empty_days_not_certified":True,"publication_time_verified":False}

def run(folder):
    folder=Path(folder).absolute()
    require(not any(p._is_reparse(x) or not x.is_dir() or (x/".git").exists() for x in (folder,*folder.parents)),"PRIVATE_FOLDER")
    raw_report=p.read_bounded(folder/"report.json",p.MAX)
    report=decode(raw_report)
    require(report["status"]=="V107_SOURCE_DISCOVERY_COMPLETE" and report["model_release"]=="BLOCKED","PARENT_STATUS")
    expected=[(m,k,a,b) for m,k in p.URLS for a,b in p.WINDOWS][:-1]
    receipts=report["receipts"]
    require(len(receipts)==report["http_request_attempts"]==7 and report["structured_responses"]==6,"PARENT_COUNT")
    results=[]
    for r,identity in zip(receipts,expected,strict=True):
        m,k,a,b=identity
        require((r["market"],r["kind"],r["start"],r["end"])==identity,"RECEIPT_ORDER")
        url,params=p.job(*identity)
        require(r["url"]==url and r["params"]==params,"REQUEST_SCOPE")
        stem=f"{m}-{k}-{a}"
        require(decode(p.read_bounded(folder/(stem+".receipt.json"),p.MAX))==r,"RECEIPT_PARITY")
        raw=p.read_bounded(folder/(stem+".raw"),p.MAX)
        require(len(raw)==r["bytes"] and p.sha(raw)==r["sha256"],"RAW_HASH")
        t=datetime.fromisoformat(r["captured_at_utc"])
        require(t.utcoffset()==timedelta(0),"CAPTURE_TIME")
        obj=decode(raw)
        x={"market":m,"kind":k,"start":a,"end":b,"sha256":r["sha256"],"profile":profile(obj)}
        if identity==expected[-1]:
            require(r["sha256"]==PIN and r["status"]=="BLOCKED_SOURCE_REVIEW" and r["error_code"]=="FIELD_SCHEMA_REVIEW","BLOCKED_SOURCE_PIN")
            try:
                p.inspect(raw)
            except ValueError as e:
                require(str(e)=="FIELD_SCHEMA_REVIEW","ERROR_PARITY")
            else:
                raise ValueError("EXPECTED_SCHEMA_FAILURE")
        else:
            require(r["status"]=="JSON_STRUCTURE_OBSERVED","RECEIPT_STATUS")
            require(all(r.get(key)==value for key,value in p.inspect(raw).items()),"STRUCTURE_PARITY")
            if (m,k)==("tpex","attention"):
                x["attention_scope"]=attention_scope(obj,a,b)
        results.append(x)
    return {"status":"V107B_OFFLINE_SCHEMA_REPLAY_COMPLETE","parent_report_sha256":p.sha(raw_report),
            "verified_raw_receipts":len(results),"results":results,
            "tpex_disposition_schema_admitted":False,"historical_coverage_verified":False,
            "publication_vintage_verified":False,"approved_disposition_rows":0,
            "approved_training_rows":0,"http_requests":0,"production_neon_writes":0,
            "line_messages_sent":0,"model_release":"BLOCKED","trade_authorized":False}

def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--folder",type=Path,required=True)
    ap.add_argument("--output",type=Path,required=True)
    a=ap.parse_args()
    require(a.output.absolute().parent==a.folder.absolute().parent and a.output.suffix==".json" and not a.output.exists(),"OUTPUT_SCOPE")
    report=run(a.folder)
    p.write_json(a.output,report)
    print(json.dumps(report,ensure_ascii=False,indent=2,allow_nan=False))
    print(a.output)

if __name__=="__main__":
    main()
