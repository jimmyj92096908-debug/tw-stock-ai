"""Offline daily source-envelope replay and exact table-header census, no writes."""
import argparse
import base64
from collections import Counter,defaultdict
from datetime import date
import gzip
import hashlib
import json
from pathlib import Path
import re
from urllib.parse import urlsplit
from scripts.v51_institutional_cache_inventory import FOLDERS,LIMIT,filename_date,decode
from scripts.v51_issuer_depth import load_frozen_calendar,EXPECTED_HASH
from scripts.v51_archive_reconcile import _is_reparse

def iso(v):
    if not isinstance(v,str):
        return None
    m=re.fullmatch(r"(\d{3,4})[-/]?(\d{2})[-/]?(\d{2})",v.strip())
    if not m:
        return None
    y,mo,d=map(int,m.groups())
    try:
        return date(y+1911 if len(m[1])==3 else y,mo,d).isoformat()
    except ValueError:
        return None

def read(path,root):
    if _is_reparse(path) or not path.resolve().is_relative_to(root.resolve()):
        raise ValueError("PATH_ESCAPE")
    a=path.stat()
    if not 0<a.st_size<=LIMIT:
        raise ValueError("FILE_LIMIT")
    raw=path.read_bytes()
    b=path.stat()
    if len(raw)!=a.st_size or a.st_size!=b.st_size or a.st_mtime_ns!=b.st_mtime_ns:
        raise ValueError("FILE_CHANGED")
    sha=hashlib.sha256(raw).hexdigest()
    if path.suffix.lower()==".gz":
        import io
        with gzip.GzipFile(fileobj=io.BytesIO(raw)) as f:
            raw=f.read(LIMIT+1)
        if len(raw)>LIMIT:
            raise ValueError("DECOMPRESSED_LIMIT")
    return sha,raw,decode(raw)

def source_endpoint(obj):
    v=obj.get("url")
    if not isinstance(v,str):
        return None
    u=urlsplit(v)
    if u.scheme!="https" or u.username or u.password or u.hostname not in ("www.twse.com.tw","www.tpex.org.tw"):
        return None
    return u.hostname+u.path

def tables(obj,market):
    if not isinstance(obj,dict):
        raise ValueError("ROOT")
    if market=="twse":
        return [obj]
    v=obj.get("tables")
    if not isinstance(v,list) or not 1<=len(v)<=8 or not all(isinstance(t,dict) for t in v):
        raise ValueError("TABLES")
    return v

def replay(obj,market,day):
    if not isinstance(obj,dict) or iso(obj.get("date"))!=day:
        return "RESPONSE_DATE_MISMATCH",[]
    if obj.get("stat") not in ("OK","ok"):
        return "RESPONSE_STATUS_NOT_OK",[]
    out=[]
    for t in tables(obj,market):
        if "date" in t and iso(t["date"])!=day:
            return "TABLE_DATE_MISMATCH",[]
        fields=t.get("fields");rows=t.get("data")
        if not isinstance(fields,list) or not 1<=len(fields)<=100 or not all(isinstance(f,str) and len(f)<=240 for f in fields) or not isinstance(rows,list) or len(rows)>10000:
            return "TABLE_SCHEMA_UNRECOGNIZED",[]
        out.append({"fields":fields,"rows":len(rows),
                    "equal_width_rows":sum(isinstance(r,list) and len(r)==len(fields) for r in rows)})
    return "DATE_AND_TABLE_STRUCTURE_MATCH",out

def run(root,calendar,*,on_bound=None):
    ref=set(calendar)
    result={}
    for market,name in FOLDERS.items():
        folder=root/name
        if not folder.is_dir() or _is_reparse(folder) or not folder.resolve().is_relative_to(root.resolve()):
            raise ValueError("CACHE_DIRECTORY")
        paths=sorted(p for p in folder.iterdir() if p.is_file() and p.suffix.lower() in (".json",".gz"))
        if len(paths)>5000:
            raise ValueError("FILE_COUNT")
        counts=Counter();days=defaultdict(list);headers={};endpoints=Counter();schema_counts=Counter()
        for p in paths:
            d=filename_date(p.name)
            sha,raw,obj=read(p,root)
            counts["files_read"]+=1
            if d not in ref:
                counts["outside_or_undated"]+=1
                continue
            if not isinstance(obj,dict):
                counts["unsupported_root"]+=1
                continue
            schema_counts[",".join(sorted(obj))]+=1
            if "raw_base64" in obj:
                body=base64.b64decode(obj["raw_base64"],validate=True)
                if len(body)>LIMIT or hashlib.sha256(body).hexdigest()!=obj.get("sha256"):
                    counts["embedded_hash_mismatch"]+=1
                    continue
                endpoint=source_endpoint(obj)
                if endpoint:
                    endpoints[endpoint]+=1
                if not endpoint or not endpoint.startswith("www."+market+".org.tw" if market=="tpex" else "www.twse.com.tw"):
                    counts["embedded_endpoint_unverified"]+=1
                    continue
                days[d].append(("embedded",hashlib.sha256(body).hexdigest(),decode(body)))
                counts["embedded_hash_matches"]+=1
            elif "fields" in obj or "tables" in obj:
                days[d].append(("response",hashlib.sha256(raw).hexdigest(),obj))
            else:
                # Receipt schemas are inventoried; matching a digest is not an approval.
                ds={k:v for k,v in obj.items() if isinstance(v,str) and "sha256" in k.lower() and re.fullmatch("[0-9a-f]{64}",v)}
                days[d].append(("receipt",ds,obj))
        admitted=set();matched=set();year=defaultdict(Counter)
        for d,items in sorted(days.items()):
            y=year[d[:4]]
            y["candidate_dates"]+=1
            receipts=[(h,o) for k,h,o in items if k=="receipt"]
            bodies=[(k,h,o) for k,h,o in items if k!="receipt"]
            if not bodies:
                counts["no_body_dates"]+=1
                continue
            if len({h for _,h,_ in bodies})!=1:
                counts["conflicting_body_dates"]+=1
                continue
            k,h,o=bodies[0]
            if k=="embedded" or any(h in hashes.values() for hashes,_ in receipts):
                matched.add(d);y["hash_bound_dates"]+=1
            else:
                counts["response_without_matching_receipt_hash"]+=1
                continue
            if on_bound is not None:
                on_bound(market,d,o)
            status,ts=replay(o,market,d)
            counts[status]+=1
            if status!="DATE_AND_TABLE_STRUCTURE_MATCH":
                continue
            admitted.add(d);y["date_structure_match_dates"]+=1
            for t in ts:
                key=json.dumps(t["fields"],ensure_ascii=True,separators=(",",":"))
                a=headers.setdefault(key,{"fields":t["fields"],"tables":0,"rows":0,"equal_width_rows":0,"first_date":d,"last_date":d})
                a["tables"]+=1;a["rows"]+=t["rows"];a["equal_width_rows"]+=t["equal_width_rows"];a["last_date"]=d
        for yy in sorted({d[:4] for d in calendar}):
            year[yy]["reference_sessions"]=sum(d.startswith(yy) for d in calendar)
        result[market]={"counts":dict(counts),"hash_bound_dates":len(matched),
            "date_structure_match_dates":len(admitted),"reference_dates_without_date_structure_match":len(ref-admitted),
            "by_year":dict(year),"envelope_key_signatures":dict(schema_counts),"embedded_endpoints":dict(endpoints),
            "table_header_signatures":list(headers.values())}
    return {"status":"DAILY_INSTITUTIONAL_ENVELOPE_REPLAY_COMPLETE","reference_sha256":EXPECTED_HASH,
        "markets":result,"receipt_digest_match_not_source_authentication":True,
        "raw_row_arithmetic_not_yet_validated":True,"historical_publication_time_verified":False,
        "approved_training_rows":0,"model_fit_runs":0,"http_requests":0,
        "production_neon_writes":0,"line_messages_sent":0,"model_release":"BLOCKED"}

if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--root",type=Path,required=True)
    p.add_argument("--calendar-supplement",type=Path,required=True)
    a=p.parse_args()
    print(json.dumps(run(a.root,load_frozen_calendar(a.root,a.calendar_supplement)),indent=2,ensure_ascii=True,allow_nan=False))
