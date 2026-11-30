"""Offline owner-exported MOPS annual cash announcement CSV candidate review."""
import argparse
import csv
from datetime import date
from decimal import Decimal
import hashlib
import io
import json
from pathlib import Path
import re
from scripts.v51_issuer_cash_batch import TARGETS
from scripts.v51_issuer_3416_cash_capture import write_json

SOURCE="https://mopsov.twse.com.tw/mops/web/t108sb27"
LIMIT=16*1024*1024
MAX_ROWS=30000
FIELDS=("公司代號","公司名稱","除息交易日","盈餘分配之股東現金股利(元/股)",
        "法定盈餘公積、資本公積發放之現金(元/股)")
PIN="123cbe71bdd2a0b5a3ccc5e2a765c9e771e1832d6829c4eca4744a1473d8c514"
EXPECTED={"1307":"0.8","1445":"0.1","1451":"2","1536":"1.6","1710":"0.2","1773":"3.6",
          "2308":"9.84","2317":"5.3","2354":"1.6","2357":"15","2415":"0.65","2464":"1.8",
          "2615":"5","3019":"1.9","3045":"4.3","3518":"0.5","3703":"2.5","4137":"7","4952":"5",
          "3416":"4.763854"}

def compact(s):
    return "".join(s.split()).replace("（","(").replace("）",")")

def decode_rows(raw,encoding):
    if not raw or len(raw)>LIMIT:
        raise ValueError("source byte size invalid")
    rows=[]
    for row in csv.reader(io.StringIO(raw.decode(encoding,errors="strict"),newline=""),strict=True):
        if len(rows)>=MAX_ROWS or len(row)>100 or any(len(c)>10000 for c in row):
            raise ValueError("CSV structural limit exceeded")
        rows.append(row)
    return rows

def parse_day(s):
    m=re.fullmatch(r"([0-9]{3}|[0-9]{4})[/-]([0-9]{1,2})[/-]([0-9]{1,2})",s.strip())
    if not m:
        raise ValueError("invalid ex date")
    y,mn,d=map(int,m.groups())
    if y<1000:
        y+=1911
    if not 2000<=y<=2100:
        raise ValueError("out of range year")
    return date(y,mn,d).isoformat()

def amount(s):
    s=s.strip()
    if not re.fullmatch(r"(?:[0-9]+|[0-9]{1,3}(?:,[0-9]{3})+)(?:\.[0-9]{1,12})?",s):
        raise ValueError("cash component not explicitly numeric")
    return Decimal(s.replace(",",""))

def review(raw,encoding="utf-8-sig"):
    rows=decode_rows(raw,encoding)
    headers=[(i,[compact(c) for c in r]) for i,r in enumerate(rows) if set(FIELDS)<=set(map(compact,r))]
    if len(headers)!=1 or headers[0][0]>12:
        raise ValueError("unique supported CSV header required; use --inspect")
    hi,h=headers[0]
    if any(h.count(k)!=1 for k in FIELDS):
        raise ValueError("duplicate required column")
    ix=[h.index(k) for k in FIELDS]
    targets={sid for sid,day in TARGETS}
    grouped={}; bad={}; considered=0
    for i,r in enumerate(rows[hi+1:],hi+2):
        if len(r)<=ix[0]:
            continue
        sid=r[ix[0]].strip()
        if sid not in targets:
            continue
        considered+=1
        if len(r)!=len(h):
            bad.setdefault(sid,[]).append({"record":i,"reason":"row width mismatch"})
            continue
        code,name,ex,earnings,reserves=[r[x].strip() for x in ix]
        if not ex or ex in ("-","--"):
            continue
        try:
            day=parse_day(ex)
        except ValueError:
            bad.setdefault(sid,[]).append({"record":i,"reason":"invalid ex date"})
            continue
        if (sid,day) in TARGETS:
            grouped.setdefault((sid,day),[]).append((i,name,earnings,reserves,r))
    candidates=[]; unresolved=[]
    for sid,day in sorted(TARGETS):
        records=grouped.get((sid,day),[])
        if sid in bad or len(records)!=1:
            unresolved.append({"stock_id":sid,"ex_date":day,
                "reason":"malformed target company row" if sid in bad else "missing event" if not records else "multiple event rows; revision order not verified",
                "matching_records":[x[0] for x in records],"malformed_records":bad.get(sid,[])})
            continue
        i,name,earnings,reserves,r=records[0]
        try:
            total=amount(earnings)+amount(reserves)
            if total<=0 or not name:
                raise ValueError("positive cash and company name required")
        except ValueError as exc:
            unresolved.append({"stock_id":sid,"ex_date":day,"reason":str(exc),"matching_records":[i],
                               "earnings_raw":earnings,"reserves_raw":reserves})
            continue
        exchange=EXPECTED.get(sid)
        candidates.append({"stock_id":sid,"market_assumed_from_owner_selection":"twse","ex_date":day,
            "company_name":name,"cash_ntd_per_share":format(total,"f"),
            "earnings_raw":earnings,"reserves_raw":reserves,"source_record_number":i,"source_row":r,
            "exchange_component_previously_reported":exchange,
            "exact_exchange_match":None if exchange is None else total==Decimal(exchange),
            "new_cash_witness_approved":False})
    return {"status":"MOPS_OWNER_EXPORT_CANDIDATE_REVIEW_ONLY",
        "source_url_claimed_by_owner":SOURCE,"source_raw_sha256":hashlib.sha256(raw).hexdigest(),
        "source_bytes":len(raw),"encoding":encoding,"csv_records":len(rows),"target_company_records":considered,
        "priority_roster_size":len(TARGETS),"prior_target_sha256":PIN,"candidate_count":len(candidates),
        "candidates":candidates,"unresolved":unresolved,"source_header":rows[hi],
        "owner_export_origin_independently_verified":False,"historical_publication_time_verified":False,
        "prior_event_binding_recomputed":False,"cash_entitlement_verified":False,
        "corporate_action_coverage_verified":False,"new_cash_witnesses":0,"approved_total_return_rows":0,
        "approved_training_rows":0,"model_fit_runs":0,"http_requests":0,"production_neon_writes":0,
        "line_messages_sent":0,"model_release":"BLOCKED"}

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--source",required=True,type=Path)
    p.add_argument("--encoding",choices=("utf-8-sig","cp950"),default="utf-8-sig")
    p.add_argument("--inspect",action="store_true")
    p.add_argument("--output",type=Path)
    a=p.parse_args()
    with a.source.open("rb") as f:
        raw=f.read(LIMIT+1)
    if a.inspect:
        if a.output:
            p.error("--inspect does not write output")
        rows=decode_rows(raw,a.encoding)
        result={"status":"CSV_SCHEMA_INSPECTION_ONLY","source_raw_sha256":hashlib.sha256(raw).hexdigest(),
                "csv_records":len(rows),"first_records":rows[:8],"model_release":"BLOCKED"}
    else:
        result=review(raw,a.encoding)
        if a.output:
            write_json(a.output,result)
    print(json.dumps(result,ensure_ascii=True,indent=2,allow_nan=False))
if __name__=="__main__":
    main()
