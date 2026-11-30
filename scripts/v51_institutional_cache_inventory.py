"""Bounded local daily institutional cache inventory. Filename dates are not source proof."""
import argparse
import base64
from collections import Counter,defaultdict
from datetime import date
import gzip
import hashlib
import io
import json
from pathlib import Path
import re
from scripts.v51_integrated_ridge_research import unique,finite,reject
from scripts.v51_issuer_depth import load_frozen_calendar,EXPECTED_HASH
from scripts.v51_archive_reconcile import _is_reparse

FOLDERS={"twse":"official-twse-institutional-cache","tpex":"v3-tpex-institutional-official-cache"}
LIMIT=16*1024**2
DATE=re.compile(r"(?<!\d)(20\d{2})[-_]?(\d{2})[-_]?(\d{2})(?!\d)")
def filename_date(name):
    out=set()
    for m in DATE.finditer(name):
        try:
            out.add(date(*map(int,m.groups())).isoformat())
        except ValueError:
            return None
    return next(iter(out)) if len(out)==1 else None

def decode(raw):
    return json.loads(raw.decode("utf-8-sig"),object_pairs_hook=unique,parse_float=finite,parse_constant=reject)

def describe(obj):
    if isinstance(obj,list):
        first=next((r for r in obj if isinstance(r,dict)),None)
        return {"kind":"list","rows":len(obj),"first_object_keys":sorted(first)[:80] if first else []}
    if not isinstance(obj,dict):
        return {"kind":type(obj).__name__}
    fields={}
    for k,v in obj.items():
        if isinstance(v,list):
            item={"length":len(v)}
            if k in ("fields","columns","headers") and all(isinstance(x,str) and len(x)<=120 for x in v) and len(v)<=100:
                item["column_labels"]=v
            elif v and isinstance(v[0],dict):
                item["first_object_keys"]=sorted(v[0])[:80]
            elif v and isinstance(v[0],list):
                item["first_array_width"]=len(v[0])
            fields[k]=item
        elif isinstance(v,dict):
            fields[k]={"object_keys":sorted(v)[:80]}
    return {"kind":"object","keys":sorted(obj)[:100],"containers":fields}

def sample(path,root):
    if not path.resolve().is_relative_to(root.resolve()) or _is_reparse(path):
        raise ValueError("PATH_ESCAPE")
    before=path.stat()
    if not 0<before.st_size<=LIMIT:
        return {"status":"SIZE_LIMIT"}
    raw=path.read_bytes()
    after=path.stat()
    if len(raw)!=before.st_size or before.st_mtime_ns!=after.st_mtime_ns or before.st_size!=after.st_size:
        raise ValueError("FILE_CHANGED")
    meta={"file":path.relative_to(root).as_posix(),"file_sha256":hashlib.sha256(raw).hexdigest()}
    try:
        if path.suffix.lower()==".gz":
            with gzip.GzipFile(fileobj=io.BytesIO(raw)) as f:
                raw=f.read(LIMIT+1)
            if len(raw)>LIMIT:
                return {**meta,"status":"DECOMPRESSED_SIZE_LIMIT"}
        obj=decode(raw)
        meta["schema"]=describe(obj)
        if isinstance(obj,dict) and isinstance(obj.get("raw_base64"),str):
            body=base64.b64decode(obj["raw_base64"],validate=True)
            if len(body)>LIMIT:
                return {**meta,"status":"RAW_SIZE_LIMIT"}
            sha=hashlib.sha256(body).hexdigest()
            meta["embedded_raw_sha256"]=sha
            meta["matching_hash_fields"]=[k for k,v in obj.items() if isinstance(v,str) and v==sha and "sha256" in k.lower()]
            try:
                meta["embedded_schema"]=describe(decode(body))
            except (ValueError,UnicodeError):
                meta["embedded_schema"]={"kind":"non_json_or_unrecognized_encoding"}
        return {**meta,"status":"SCHEMA_INSPECTED_NOT_SOURCE_VERIFIED"}
    except (ValueError,UnicodeError,OSError,RecursionError):
        return {**meta,"status":"UNRECOGNIZED_SAMPLE"}

def run(root,calendar):
    ref=set(calendar)
    output={}
    for market,name in FOLDERS.items():
        folder=root/name
        if not folder.is_dir():
            output[market]={"status":"NOT_FOUND"}
            continue
        if _is_reparse(folder) or not folder.resolve().is_relative_to(root.resolve()):
            raise ValueError("PATH_ESCAPE")
        files=sorted(p for p in folder.iterdir() if p.is_file() and p.suffix.lower() in (".json",".gz"))
        if len(files)>5000:
            raise ValueError("FILE_LIMIT")
        dates=defaultdict(list)
        groups=defaultdict(list)
        undated=0
        for p in files:
            if _is_reparse(p):
                raise ValueError("REPARSE_FILE")
            d=filename_date(p.name)
            if d is None:
                undated+=1
                continue
            dates[d].append(p)
            kind="receipt" if ".receipt." in p.name.lower() else "response" if ".response." in p.name.lower() else "other"
            groups[(d[:4],kind,p.suffix.lower())].append((d,p))
        present=set(dates)&ref
        years={}
        for y in sorted({d[:4] for d in calendar}):
            expected={d for d in calendar if d.startswith(y)}
            have=expected&present
            years[y]={"reference_sessions":len(expected),"filename_date_candidates":len(have),"missing_filename_dates":len(expected-have)}
        # Sample first and last per year / file role. No raw values or entire cache bodies emitted.
        samples=[]
        for group,rows in sorted(groups.items()):
            rows.sort()
            for _,p in ([rows[0]] if len(rows)==1 else [rows[0],rows[-1]]):
                samples.append(sample(p,root))
        if len(samples)>100:
            raise ValueError("SAMPLE_LIMIT")
        output[market]={"status":"INVENTORY_COMPLETE","folder":name,"files":len(files),
            "undated_files":undated,"distinct_filename_dates":len(dates),
            "reference_dates_with_filename_candidates":len(present),
            "reference_dates_without_filename_candidates":len(ref-present),
            "outside_reference_filename_dates":len(set(dates)-ref),
            "files_per_date_histogram":dict(Counter(map(len,dates.values()))),
            "by_year":years,"sampled_schemas":samples}
    return {"status":"DAILY_INSTITUTIONAL_CACHE_INVENTORY_COMPLETE","reference_sha256":EXPECTED_HASH,
        "reference_sessions":len(calendar),"markets":output,
        "filename_dates_not_source_date_proof":True,"sample_hashes_not_independent_source_authentication":True,
        "all_daily_rows_not_yet_replayed":True,"approved_training_rows":0,"model_fit_runs":0,
        "production_neon_writes":0,"line_messages_sent":0,"http_requests":0,"model_release":"BLOCKED"}

if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--root",type=Path,required=True)
    p.add_argument("--calendar-supplement",type=Path,required=True)
    a=p.parse_args()
    print(json.dumps(run(a.root,load_frozen_calendar(a.root,a.calendar_supplement)),indent=2,ensure_ascii=True,allow_nan=False))
