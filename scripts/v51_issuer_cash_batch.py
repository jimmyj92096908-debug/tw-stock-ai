"""Bounded issuer batch pilot; explicit amounts, not approved labels."""
import argparse
import datetime as dt
import hashlib
import json
from pathlib import Path
from decimal import Decimal
import urllib.request
from scripts.v51_issuer_3416_cash_capture import Tables, NoRedirect, LIMIT, verify_directory, write_json

# Reviewed issuer tables, deliberately exact row/column schema. Add sources by review.
SPECS = {
    "3045": ("https://english.taiwanmobile.com/english/investor/dividend.html",
             ("Year","Cash dividend","Stock dividend","Total dividend","Ex-date (cash dividend)","Ex-date (stock dividend)"),
             ("2023","4.3","0","4.3","June 30, 2023","--"), "2023-06-30", 1, 2),
    "2357": ("https://www.asus.com/EVENT/Investor/C/stock_shareholder",
             ("年度","除息日","現金股利 每股新台幣","股票股利 每股新台幣","現金股利總額 新台幣百萬元","現金股利派息比率"),
             ("2022","2023-07-04","15.00","N/A","11,141","76%"), "2023-07-04", 2, 3),
}
PRIORITY = {
    "2023-06-30": "1445 2308 3019 3045 3416 3518 3703 3711 4137 4916 4952".split(),
    "2023-07-03": "1307 1451 1536 2415 2464 2615 3413 6591".split(),
    "2023-07-04": "1710 1773 2317 2354 2357".split(),
}
TARGETS = {(s,d) for d, ids in PRIORITY.items() for s in ids}
PIN = "123cbe71bdd2a0b5a3ccc5e2a765c9e771e1832d6829c4eca4744a1473d8c514"

def compact(s):
    return "".join(s.split())

def parse(sid, raw):
    url, header, expected, day, amount_i, stock_i = SPECS[sid]
    if not raw or len(raw)>LIMIT:
        raise ValueError("body size")
    p=Tables()
    p.feed(raw.decode("utf-8-sig", errors="strict"))
    p.close()
    if p.depth:
        raise ValueError("unclosed table")
    normalized=tuple(map(compact,header))
    matches=[(t,i) for t in p.tables for i,r in enumerate(t) if tuple(map(compact,r))==normalized]
    if len(matches)!=1:
        raise ValueError("missing or duplicate header")
    t,i=matches[0]
    rows=[r for r in t[i+1:] if r and compact(r[0])==expected[0]]
    if len(rows)!=1 or tuple(map(compact,rows[0]))!=tuple(map(compact,expected)):
        raise ValueError("target row absent, changed or duplicated")
    amount=Decimal(rows[0][amount_i])
    if not amount.is_finite() or amount<=0 or (sid,day) not in TARGETS:
        raise ValueError("invalid amount or event")
    return {"stock_id":sid,"market":"twse","ex_date":day,
            "cash_ntd_per_share":format(amount,"f"),"stock_dividend_reported":rows[0][stock_i],
            "source_url":url,"raw_sha256":hashlib.sha256(raw).hexdigest(),
            "source_row":list(rows[0])}

def receipt(sid,raw,stamp):
    if not raw or len(raw)>LIMIT:
        raise ValueError("body size")
    when=dt.datetime.fromisoformat(stamp)
    if when.utcoffset()!=dt.timedelta(0) or when>dt.datetime.now(dt.timezone.utc):
        raise ValueError("invalid observation time")
    return {"schema":"v51-issuer-batch-v1","stock_id":sid,"source_url":SPECS[sid][0],
            "observed_at_utc":stamp,"http_status":200,"media_type":"text/html",
            "raw_size_bytes":len(raw),"raw_sha256":hashlib.sha256(raw).hexdigest()}

def verify_one(sid,path):
    with (path/"source.html").open("rb") as f:
        raw=f.read(LIMIT+1)
    with (path/"receipt.json").open("rb") as f:
        blob=f.read(16385)
    if len(blob)>16384:
        raise ValueError("receipt size")
    r=json.loads(blob)
    if r!=receipt(sid,raw,r["observed_at_utc"]):
        raise ValueError("receipt mismatch")
    return {**parse(sid,raw),"observed_at_utc":r["observed_at_utc"],
            "receipt_content_consistency_verified":True}

def capture_one(sid,path):
    url=SPECS[sid][0]
    path.mkdir(exist_ok=False)
    opener=urllib.request.build_opener(NoRedirect())
    req=urllib.request.Request(url,headers={"User-Agent":"Mozilla/5.0","Accept":"text/html","Accept-Encoding":"identity"})
    with opener.open(req,timeout=20) as r:
        if r.status!=200 or r.geturl()!=url or r.headers.get_content_type()!="text/html":
            raise ValueError("unexpected response")
        raw=r.read(LIMIT+1)
        stamp=dt.datetime.now(dt.timezone.utc).isoformat()
    rec=receipt(sid,raw,stamp)
    with (path/"source.html").open("xb") as f:
        f.write(raw)
    write_json(path/"receipt.json",rec)
    return verify_one(sid,path)

def summarize(rows,errors,attempts):
    keys=[(r["stock_id"],r["ex_date"]) for r in rows]
    if len(keys)!=len(set(keys)) or not set(keys)<=TARGETS:
        raise ValueError("invalid candidate roster")
    missing=sorted(TARGETS-set(keys))
    return {"status":"ISSUER_BATCH_CANDIDATE_REVIEW_ONLY","priority_target_sha256_previously_reported":PIN,
            "priority_roster_size":len(TARGETS),"independent_issuer_candidates":len(rows),
            "candidates":rows,"errors":errors,"remaining_priority_events":[list(k) for k in missing],
            "affected_5d_paths_previously_reported":4*len(rows),"affected_20d_paths_previously_reported":19*len(rows),
            "prior_event_binding_recomputed":False,"receipt_independently_authenticated":False,
            "historical_publication_time_verified":False,"cash_entitlement_verified":False,
            "corporate_action_coverage_verified":False,"new_cash_witnesses":0,
            "approved_total_return_rows":0,"approved_training_rows":0,"model_fit_runs":0,
            "http_request_attempts":attempts,"production_neon_writes":0,"line_messages_sent":0,"model_release":"BLOCKED"}

def batch(path,prior,capture=False):
    # Reuse the successfully verified 3416 directory, not another HTTP request.
    old=verify_directory(prior)
    if old["raw_sha256"]!="c5f3e14bff3df81aad83c980ac0bb7c61e38684d5e689d69f168cb1a825b1ff1":
        raise ValueError("3416 prior owner evidence drift")
    rows=[old]; errors={}; attempts=0
    if capture:
        path.mkdir(exist_ok=False)
    for sid in sorted(SPECS):
        try:
            if capture:
                attempts+=1
                rows.append(capture_one(sid,path/sid))
            else:
                rows.append(verify_one(sid,path/sid))
        except (OSError,ValueError,KeyError,TypeError) as exc:
            errors[sid]=type(exc).__name__+": "+str(exc)[:240]
    report=summarize(rows,errors,attempts)
    if capture:
        write_json(path/"batch_candidate.json",report)
    return report

if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    g=p.add_mutually_exclusive_group(required=True)
    g.add_argument("--capture",type=Path)
    g.add_argument("--verify",type=Path)
    p.add_argument("--prior-3416",type=Path,required=True)
    a=p.parse_args()
    print(json.dumps(batch(a.capture or a.verify,a.prior_3416,a.capture is not None),indent=2,ensure_ascii=True,allow_nan=False))
