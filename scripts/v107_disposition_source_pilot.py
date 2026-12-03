"""Bounded historical notice source discovery; no semantic admission.

The four URL/parameter combinations are candidate public query endpoints.
Even successful JSON responses cannot establish range completeness or vintage.
Raw public responses are preserved locally; no database or paid service.
"""
import argparse
from datetime import date,datetime,timezone
import hashlib
import json
from pathlib import Path
import shutil
import time
from scripts.v51_continuation_seed import _is_reparse,read_bounded

WINDOWS=(("2023-03-06","2023-03-10"),("2026-11-23","2026-11-27"))
URLS={
    ("twse","attention"):"https://www.twse.com.tw/rwd/zh/announcement/notice",
    ("twse","disposition"):"https://www.twse.com.tw/rwd/zh/announcement/punish",
    ("tpex","attention"):"https://www.tpex.org.tw/www/zh-tw/bulletin/attention",
    ("tpex","disposition"):"https://www.tpex.org.tw/www/zh-tw/bulletin/disposal",
}
MAX=4*1024*1024

def require(ok,code):
    if not ok:
        raise ValueError(code)

def job(m,k,start,end):
    require((m,k) in URLS and (start,end) in WINDOWS,"JOB_SCOPE")
    def fmt(s):
        d=date.fromisoformat(s)
        return d.strftime("%Y%m%d") if m=="twse" else f"{d.year-1911:03d}/{d.month:02d}/{d.day:02d}"
    return URLS[m,k],{"startDate":fmt(start),"endDate":fmt(end),"response":"json"}

def sha(raw):
    return hashlib.sha256(raw).hexdigest()

def inspect(raw):
    require(isinstance(raw,bytes) and 0<len(raw)<=MAX,"BODY_SIZE")
    def unique(pairs):
        out={}
        for k,v in pairs:
            require(k not in out,"JSON_DUPLICATE_KEY")
            out[k]=v
        return out
    def bad_constant(x):
        raise ValueError("NONFINITE_JSON")
    obj=json.loads(raw.decode("utf-8-sig"),object_pairs_hook=unique,parse_constant=bad_constant)
    require(isinstance(obj,dict),"JSON_OBJECT")
    require(obj.get("stat") in ("OK","ok"),"SOURCE_STATUS_REVIEW")
    tables=obj.get("tables",[])
    require(isinstance(tables,list) and len(tables)<=20,"TABLES")
    summaries=[]
    for table in [obj,*tables]:
        require(isinstance(table,dict),"TABLE_OBJECT")
        if "fields" not in table and "data" not in table:
            continue
        f,rows=table.get("fields"),table.get("data")
        require(isinstance(f,list) and 0<len(f)<=100 and all(isinstance(x,str) and x.strip() for x in f),"FIELD_SCHEMA_REVIEW")
        require(isinstance(rows,list) and len(rows)<=30000,"ROW_SCHEMA_REVIEW")
        require(all(isinstance(x,list) and len(x)==len(f) for x in rows),"ROW_WIDTH_REVIEW")
        title=table.get("title","")
        require(isinstance(title,str) and len(title)<=2000,"TITLE")
        summaries.append({"fields":f,"rows":len(rows),"title":title,
                          "first_row":rows[0] if rows else None,
                          "last_row":rows[-1] if rows else None,
                          "data_sha256":sha(json.dumps(rows,ensure_ascii=False,separators=(",",":"),allow_nan=False).encode("utf-8"))})
    require(bool(summaries),"NO_RECOGNIZED_TABLE")
    meta={k:obj[k] for k in ("date","startDate","endDate","title","total") if k in obj}
    return {"top_keys":sorted(obj),"response_metadata":meta,"tables":summaries,
            "date_scope_verified":False,"schema_semantics_verified":False,
            "no_rows_not_proof_of_no_notices":True}

def fetch(m,k,start,end):
    import requests
    url,params=job(m,k,start,end)
    with requests.get(url,params=params,headers={"User-Agent":"TaiwanStockResearch/1.0","Accept":"application/json"},
                      timeout=(15,60),allow_redirects=False,stream=True) as r:
        require(r.status_code==200,"HTTP_STATUS_"+str(r.status_code))
        body=bytearray()
        for chunk in r.iter_content(65536):
            body.extend(chunk)
            require(len(body)<=MAX,"BODY_SIZE")
    require(bool(body),"EMPTY_BODY")
    return bytes(body)

def write_json(p,o):
    with p.open("x",encoding="utf-8") as f:
        json.dump(o,f,ensure_ascii=False,indent=2,allow_nan=False)

def run(root,out):
    root=Path(root).absolute();out=Path(out).absolute()
    require(out.parent==root and not out.exists() and not out.is_symlink()
            and not any(_is_reparse(p) or not p.is_dir() or (p/".git").exists() for p in (root,*root.parents)),"PRIVATE_OUTPUT")
    require(shutil.disk_usage(root).free>=1024**3,"FREE_SPACE")
    out.mkdir(exist_ok=False)
    receipts=[]
    # Each endpoint has its own stop-on-failure boundary. Never retry or
    # substitute dates. At most two attempts per endpoint, eight in total.
    for m,k in URLS:
        for start,end in WINDOWS:
            if receipts:
                time.sleep(5)
            url,params=job(m,k,start,end)
            receipt={"market":m,"kind":k,"start":start,"end":end,"url":url,"params":params}
            stem=f"{m}-{k}-{start}"
            try:
                raw=fetch(m,k,start,end)
                path=out/(stem+".raw")
                with path.open("xb") as f:
                    f.write(raw)
                require(read_bounded(path,MAX)==raw,"RAW_READBACK")
                receipt.update(captured_at_utc=datetime.now(timezone.utc).isoformat(),bytes=len(raw),sha256=sha(raw))
                receipt.update(inspect(raw))
                receipt["status"]="JSON_STRUCTURE_OBSERVED"
            except Exception as e:
                receipt.update(status="BLOCKED_SOURCE_REVIEW",error_type=type(e).__name__,
                               error_code=str(e) if isinstance(e,ValueError) and str(e).isascii() and str(e).replace("_","").isalnum() and len(str(e))<100 else "REVIEW_REQUIRED")
            write_json(out/(stem+".receipt.json"),receipt)
            receipts.append(receipt)
            print(m,k,start,receipt["status"],flush=True)
            if receipt["status"]!="JSON_STRUCTURE_OBSERVED":
                break
    comparisons=[]
    for m,k in URLS:
        both=[r for r in receipts if (r["market"],r["kind"])==(m,k) and r["status"]=="JSON_STRUCTURE_OBSERVED"]
        different=None
        if len(both)==2:
            different=[x["data_sha256"] for x in both[0]["tables"]]!=[x["data_sha256"] for x in both[1]["tables"]]
        comparisons.append({"market":m,"kind":k,"structured_responses":len(both),"table_data_changed_between_windows":different})
    report={"status":"V107_SOURCE_DISCOVERY_COMPLETE","http_request_attempts":len(receipts),
            "max_requests":8,"structured_responses":sum(x["status"]=="JSON_STRUCTURE_OBSERVED" for x in receipts),
            "receipts":receipts,"comparisons":comparisons,"query_scope_verified":False,
            "historical_coverage_verified":False,"publication_vintage_verified":False,
            "approved_disposition_rows":0,"approved_training_rows":0,
            "no_automatic_retries":True,"raw_hash_not_independent_authentication":True,
            "model_release":"BLOCKED","trade_authorized":False,"production_neon_writes":0,"line_messages_sent":0}
    write_json(out/"report.json",report)
    return report

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--root",type=Path,required=True)
    p.add_argument("--output",type=Path,required=True)
    p.add_argument("--probe-eight",action="store_true",required=True)
    a=p.parse_args()
    print(json.dumps(run(a.root,a.output),ensure_ascii=False,indent=2,allow_nan=False))

if __name__=="__main__":
    main()
