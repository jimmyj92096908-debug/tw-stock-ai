"""Local monthly FMTQIK reference and V51 date-set audit, no network or writes."""
import argparse
from collections import Counter
from datetime import date
import hashlib
import json
from pathlib import Path
import re

from scripts.v51_history_batch_audit import load_batch, digest, canonical_bar, MARKETS
from scripts.v51_archive_reconcile import _is_reparse

START=date(2021,11,23)
END=date(2026,11,27)
RECIPE=(True,True,True)
MAX_FILE_BYTES=5_000_000

def months():
    y,m=START.year,START.month
    while (y,m)<=(END.year,END.month):
        yield f"{y:04d}-{m:02d}"
        y,m=(y+1,1) if m==12 else (y,m+1)

def read_file(p):
    if not p.is_file() or _is_reparse(p) or p.stat().st_size>MAX_FILE_BYTES:
        raise ValueError("FILE_MISSING_OR_UNSAFE")
    return p.read_bytes()

def date_value(raw):
    if not isinstance(raw,str):
        raise ValueError("CALENDAR_DATE_TYPE")
    match=re.fullmatch(r"([0-9]{3,4})/([0-9]{1,2})/([0-9]{1,2})",raw)
    if match:
        y,m,d=map(int,match.groups())
        return date(y+1911 if len(match[1])==3 else y,m,d)
    if re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}",raw):
        return date.fromisoformat(raw)
    raise ValueError("CALENDAR_DATE_FORMAT")

def parse_month(raw, receipt, month):
    hashes={str(receipt[k]).lower() for k in ("sha256","response_sha256","raw_sha256")
            if k in receipt and re.fullmatch(r"[0-9a-fA-F]{64}",str(receipt[k]))}
    if hashes!={hashlib.sha256(raw).hexdigest()}:
        raise ValueError("RECEIPT_HASH_MISMATCH_OR_SCHEMA")
    obj=json.loads(raw.decode("utf-8-sig"))
    if not isinstance(obj,dict) or obj.get("stat")!="OK":
        raise ValueError("CALENDAR_STATUS")
    fields=obj.get("fields")
    rows=obj.get("data")
    if not isinstance(fields,list) or fields.count("日期")!=1 or not isinstance(rows,list) or not 1<=len(rows)<=31:
        raise ValueError("CALENDAR_TABLE_SCHEMA")
    # Date column and month must agree. Do not infer dates from filenames.
    index=fields.index("日期")
    dates=set()
    for row in rows:
        if not isinstance(row,list) or len(row)!=len(fields):
            raise ValueError("CALENDAR_ROW_SCHEMA")
        d=date_value(row[index])
        if d.strftime("%Y-%m")!=month or d.weekday()>=5 or d in dates:
            raise ValueError("CALENDAR_MONTH_OR_DUPLICATE")
        dates.add(d)
    return dates

def audit(root, expected_batches=48, supplemental=None):
    root=Path(root)
    folder=root/"official-market-calendar-cache"
    if not folder.is_dir() or _is_reparse(folder):
        raise ValueError("CALENDAR_DIRECTORY_UNAVAILABLE")
    reference={}
    errors={}
    schemas=Counter()
    for month in months():
        p=folder/f"twse-fmtqik-{month}.response.json"
        try:
            raw=read_file(p)
            receipt=json.loads(read_file(folder/f"twse-fmtqik-{month}.receipt.json").decode("utf-8-sig"))
            reference[month]=parse_month(raw,receipt,month)
        except (ValueError,OSError,TypeError,KeyError,AttributeError) as e:
            errors[month]=str(e) if str(e) in {"FILE_MISSING_OR_UNSAFE","RECEIPT_HASH_MISMATCH_OR_SCHEMA","CALENDAR_STATUS","CALENDAR_TABLE_SCHEMA","CALENDAR_ROW_SCHEMA","CALENDAR_MONTH_OR_DUPLICATE","CALENDAR_DATE_TYPE","CALENDAR_DATE_FORMAT"} else type(e).__name__
            # Report only schema fields/types on failed existing response.
            try:
                obj=json.loads(read_file(p).decode("utf-8-sig"))
                if isinstance(obj,dict):
                    schema=",".join(sorted(k for k in ("stat","date","title","fields","data","tables") if k in obj))
                    schemas[schema]+=1
            except (ValueError,OSError,TypeError):
                pass
    supplemental_errors={}
    supplemental_used=[]
    if supplemental is not None:
        supplemental=Path(supplemental)
        if not supplemental.is_dir() or _is_reparse(supplemental):
            raise ValueError("SUPPLEMENTAL_DIRECTORY_UNAVAILABLE")
        for month in months():
            p=supplemental/f"twse-fmtqik-{month}.response.json"
            receipt_path=supplemental/f"twse-fmtqik-{month}.receipt.json"
            if not p.exists() and not receipt_path.exists():
                continue
            try:
                raw=read_file(p)
                receipt=json.loads(read_file(receipt_path).decode("utf-8-sig"))
                dates=parse_month(raw,receipt,month)
                if month in reference and not reference[month]<=dates:
                    raise ValueError("SUPPLEMENT_LOSES_PRIOR_DATES")
                reference[month]=dates
                errors.pop(month,None)
                supplemental_used.append(month)
            except (ValueError,OSError,TypeError,KeyError,AttributeError) as e:
                supplemental_errors[month]="SUPPLEMENT_LOSES_PRIOR_DATES" if str(e)=="SUPPLEMENT_LOSES_PRIOR_DATES" else type(e).__name__
    # Verify one already-observed matching raw digest recipe before counting dates.
    # A date enters only when at least one original row meets the same OHLCV gate.
    observed={m:set() for m in MARKETS}
    matched=0
    batch_errors=Counter()
    for n in range(1,expected_batches+1):
        try:
            obj,selected=load_batch(root/f"v51-history-batch-{n}.raw.json.gz",n,roster_kind="issuer")
            if digest(obj["rows"],RECIPE)!=obj["rows_sha256"]:
                raise ValueError("HASH_MISMATCH")
            matched+=1
            for r in obj["rows"]:
                if not isinstance(r,dict):
                    continue
                m,d=r.get("market"),r.get("trade_date")
                if m not in MARKETS or not isinstance(d,str) or d in observed[m]:
                    continue
                try:
                    bar=canonical_bar(r,selected,"issuer")
                except (ValueError,TypeError,ArithmeticError):
                    continue
                if bar is not None:
                    observed[m].add(bar[2])
        except (ValueError,OSError,EOFError,TypeError,KeyError) as e:
            batch_errors["HASH_MISMATCH" if str(e)=="HASH_MISMATCH" else type(e).__name__]+=1
    ref={d.isoformat() for dates in reference.values() for d in dates if START<=d<=END}
    comparisons={}
    for m,dates in observed.items():
        scoped={d for d in dates if START.isoformat()<=d<=END.isoformat()}
        covered={d for d in scoped if d[:7] in reference}
        comparisons[m]={"observed_dates":len(scoped),"reference_dates_in_available_months":len(ref),
            "observed_reference_dates":len(covered&ref),"reference_dates_without_observed_bar":sorted(ref-covered),
            "observed_dates_not_in_available_reference":sorted(covered-ref),
            "observed_dates_in_unavailable_months":len(scoped-covered)}
    return {"status":"LOCAL_REFERENCE_DIAGNOSTIC_COMPLETE" if matched==expected_batches else "PARTIAL_V51_DATE_EVIDENCE",
            "reference_kind":"TWSE_FMTQIK_LOCAL_RECEIPT_MATCH_NOT_INDEPENDENT_AUTHENTICATION",
            "reference_months_expected":len(list(months())),"reference_months_parsed":len(reference),
            "reference_months_by_year":dict(Counter(m[:4] for m in reference)),
            "reference_month_errors":errors,"failed_response_schema_keys":dict(schemas),
            "supplemental_months_used":supplemental_used,"supplemental_month_errors":supplemental_errors,
            "reference_dates":len(ref),"reference_date_set_sha256":hashlib.sha256(json.dumps(sorted(ref),separators=(",",":")).encode()).hexdigest(),
            "v51_batches_digest_matched":matched,"v51_batch_errors":dict(batch_errors),"markets":comparisons,
            "tpex_comparison_uses_twse_reference_only":True,"historical_calendar_coverage_verified":False,
            "official_listing_intervals_verified":False,"issuer_daily_coverage_verified":False,
            "approved_training_rows":0,"production_neon_writes":0,"line_messages_sent":0,"http_requests":0,"model_release":"BLOCKED"}

if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--root",type=Path,required=True)
    print("=== V51 CALENDAR REFERENCE AUDIT ===")
    print(json.dumps(audit(p.parse_args().root),indent=2,allow_nan=False))
