"""Merge annual owner-exported MOPS CSVs against the previously audited frozen roster."""
import argparse
from collections import Counter, defaultdict
import hashlib
import json
from pathlib import Path
from scripts.v51_mops_observed_cash import review, HEADER, OWNER_SHA, LIMIT, parse_day, decode_rows
from scripts.v51_mops_frozen_roster import validate_roster, join_pinned, TARGET_SHA
from scripts.v51_issuer_3416_cash_capture import write_json

MAX_REPORT=32*1024*1024
YEARS={2023,2024,2025,2026}
MISSING="no matching cash ex date in export"

def inspect_year(raw, year, encoding):
    rows=decode_rows(raw,encoding)
    if not rows or tuple(rows[0])!=HEADER:
        raise ValueError("annual export header mismatch")
    years=Counter()
    missing=0
    for r in rows[1:]:
        if not any(c.strip() for c in r) or tuple(r)==HEADER:
            continue
        if len(r)!=len(HEADER):
            missing+=1
            continue
        try:
            years[parse_day(r[16])[:4]]+=1
        except ValueError:
            missing+=1
    if not years or set(years)!={str(year)}:
        raise ValueError("announcement year mismatch or not observed: "+str(dict(years)))
    return {"reported_announcement_year_counts":dict(years),"unverified_announcement_year_rows":missing}

def merge_reports(keys,reports):
    candidates=defaultdict(list)
    problems=defaultdict(list)
    for year, report in reports:
        seen=set()
        for kind in ("candidates","unresolved"):
            for r in report[kind]:
                k=(r["stock_id"],r["ex_date"])
                if k not in keys or k in seen:
                    raise ValueError("source partition mismatch")
                seen.add(k)
                witness={"announcement_query_year":year,"source_raw_sha256":report["source_raw_sha256"],"record":r}
                if kind=="candidates":
                    candidates[k].append(witness)
                elif r["reason"]!=MISSING or r["matching_records"] or r["malformed_records"]:
                    problems[k].append(witness)
        if seen!=keys:
            raise ValueError("source partition incomplete")
    accepted=[]; unresolved=[]
    for sid,day in sorted(keys):
        k=(sid,day); c=candidates[k]; p=problems[k]
        if p:
            reason="source conflict or unverified event rows"
        elif not c:
            reason="no matching event in supplied exports"
        elif any(w["record"]["source_row"]!=c[0]["record"]["source_row"] for w in c[1:]):
            reason="different announcement rows across exports; revision order not verified"
        else:
            accepted.append({"stock_id":sid,"ex_date":day,"candidate":c[0]["record"],
                             "source_witnesses":c,"independent_confirmation":False})
            continue
        unresolved.append({"stock_id":sid,"ex_date":day,"reason":reason,"candidate_witnesses":c,"problem_witnesses":p})
    return accepted,unresolved

def run(rows,baseline_raw,sources):
    keys=validate_roster(rows)
    base=join_pinned(baseline_raw,rows)
    if (base["candidate_count"],base["candidate_affected_paths"])!=(594,{"5":1971,"20":8653}):
        raise ValueError("2023 BASELINE PARITY")
    reports=[(2023,base)]
    provenance=[{"announcement_query_year":2023,"source_raw_sha256":OWNER_SHA,
                 "csv_records":base["csv_records"],"candidate_count":base["candidate_count"],
                 "encoding":"cp950","source_scope_verified":False}]
    seen_years={2023}; seen_hash={OWNER_SHA}
    for year,raw,encoding in sources:
        if year not in YEARS or year in seen_years:
            raise ValueError("unexpected or repeated query year")
        digest=hashlib.sha256(raw).hexdigest()
        if digest in seen_hash:
            raise ValueError("same raw CSV supplied for another year")
        scope=inspect_year(raw,year,encoding)
        report=review(raw,encoding,target_keys=keys)
        reports.append((year,report))
        provenance.append({"announcement_query_year":year,"source_raw_sha256":digest,
                           "csv_records":report["csv_records"],"candidate_count":report["candidate_count"],
                           "encoding":encoding,"source_scope_verified":False,**scope})
        seen_hash.add(digest);seen_years.add(year)
    accepted,unresolved=merge_reports(keys,reports)
    matched={(r["stock_id"],r["ex_date"]) for r in accepted}
    pending={(r["stock_id"],r["ex_date"]) for r in unresolved}
    if matched & pending or matched | pending != keys:
        raise ValueError("merged partition mismatch")
    baseline_keys={(r["stock_id"],r["ex_date"]) for r in base["candidates"]}
    paths={str(h):sum(r[f"affected_{h}d_paths"] for r in rows if (r["stock_id"],r["ex_date"]) in matched) for h in (5,20)}
    return {"status":"MULTI_YEAR_MOPS_CANDIDATE_REVIEW_ONLY","prior_target_sha256":TARGET_SHA,
            "full_target_roster_size":len(keys),"frozen_roster_hash_verified":True,
            "baseline_candidate_count":len(baseline_keys),"candidate_count":len(matched),
            "new_candidate_events":len(matched-baseline_keys),"baseline_events_now_unresolved":len(baseline_keys-matched),
            "unresolved_count":len(pending),"supplied_announcement_years":sorted(seen_years),
            "target_events_by_ex_year":dict(Counter(day[:4] for sid,day in keys)),
            "candidate_events_by_ex_year":dict(Counter(day[:4] for sid,day in matched)),
            "unresolved_events_by_ex_year":dict(Counter(day[:4] for sid,day in pending)),
            "unresolved_reason_counts":dict(Counter(r["reason"] for r in unresolved)),
            "candidate_affected_paths":paths,"source_reports":provenance,
            "candidates":accepted,"unresolved":unresolved,
            "prior_event_binding_recomputed":False,"frozen_roster_reused":True,
            "owner_export_origin_independently_verified":False,"full_year_market_coverage_verified":False,
            "historical_publication_time_verified":False,"cash_entitlement_verified":False,
            "corporate_action_coverage_verified":False,"path_counts_not_guaranteed_recoverable_labels":True,
            "new_cash_witnesses":0,"approved_total_return_rows":0,"approved_training_rows":0,
            "model_fit_runs":0,"http_requests":0,"production_neon_writes":0,
            "line_messages_sent":0,"model_release":"BLOCKED"}

def read_bounded(path,limit):
    with Path(path).open("rb") as f:
        raw=f.read(limit+1)
    if not raw or len(raw)>limit:
        raise ValueError("empty or oversized input")
    return raw

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--prior-report",required=True,type=Path)
    p.add_argument("--baseline-csv",required=True,type=Path)
    p.add_argument("--year-csv",nargs=3,action="append",metavar=("YEAR","ENCODING","PATH"),default=[])
    p.add_argument("--output",required=True,type=Path)
    a=p.parse_args()
    if a.output.exists() or len(a.year_csv)>3:
        p.error("output exists or too many annual exports")
    prior=json.loads(read_bounded(a.prior_report,MAX_REPORT))
    rows=prior["full_target_roster"]
    sources=[]
    for year,encoding,path in a.year_csv:
        if encoding not in ("cp950","utf-8-sig"):
            p.error("unsupported encoding")
        sources.append((int(year),read_bounded(path,LIMIT),encoding))
    report=run(rows,read_bounded(a.baseline_csv,LIMIT),sources)
    write_json(a.output,report)
    print(json.dumps({k:v for k,v in report.items() if k not in ("candidates","unresolved")},indent=2,ensure_ascii=True,allow_nan=False))

if __name__=="__main__":
    main()
