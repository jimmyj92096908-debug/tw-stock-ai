"""Bounded annual TWSE reduction query pilot; raw public evidence only."""
import argparse
from collections import Counter
from datetime import date,datetime,timezone
import hashlib
import json
from pathlib import Path
import shutil
import time
import requests
from scripts import v108_corporate_action_gap_inventory as a
from scripts.v51_action_history_pilot import fetch,inspect,parameters,MAX_BYTES,SOURCES

p=a.p
require=p.require
PARENT_SHA="b675948a21f6840f9e2e5715e1b18725e265b7dccb9c9ae81534b9e4c2a83e24"
NO_MATCH="很抱歉，沒有符合條件的資料!"
PLAN=tuple((date(y,1,1),date(y,12,31) if y<2026 else date(y,11,27)) for y in range(2022,2027))

def parent_gate(path):
    raw=p.read_bounded(path,p.MAX)
    require(p.sha(raw)==PARENT_SHA,"V108A_PARENT_SHA")
    r=a.h.g.e.prior.decode(raw)
    require(r["status"]=="V108A_CORPORATE_ACTION_GAP_INVENTORY_COMPLETE"
        and r["event_identity_sha256"]==a.a.FINAL_HASH
        and r["event_identities"]==8223 and r["reference_sessions"]==1216
        and r["gap_reference_sessions"]==401
        and r["approved_training_rows"]==r["approved_total_return_rows"]==0
        and r["http_requests"]==r["production_neon_writes"]==r["line_messages_sent"]==0
        and r["model_release"]=="BLOCKED","PARENT_GATE")
    return r

def profile(raw,lo,hi,old,gaps):
    require(isinstance(raw,bytes) and 0<len(raw)<=MAX_BYTES,"RESPONSE_LIMIT")
    obj=a.h.g.e.prior.decode(raw)
    require(isinstance(obj,dict),"RESPONSE_SCHEMA")
    # Strictly recognize the no-match token, but never certify absence from it.
    status,found,n,outside=inspect(raw,"twse","reduction",lo,hi)
    ids={x[0] for x in found}
    require(all(m=="twse" and typ=="CAPITAL_REDUCTION" and lo.isoformat()<=d<=hi.isoformat()
                for m,s,d,typ in ids),"IDENTITY_SCOPE")
    expected={x for x in old if lo.isoformat()<=x[2]<=hi.isoformat()}
    new=ids-expected;missing=expected-ids
    scoped={d for d in gaps if lo.isoformat()<=d<=hi.isoformat()}
    parsed=status in ("parsed_nonempty","parsed_no_candidate")
    return {"parse_status":status,"source_stat":obj.get("stat"),
        "exact_no_match":obj.get("stat")==NO_MATCH,
        "source_rows":n,"outside_rows":outside,"candidate_occurrences":len(found),
        "distinct_candidate_identities":len(ids),"known_in_window":len(expected),
        "known_reproduced":len(ids&expected),"known_not_reproduced":sorted(missing),
        "new_candidate_identities":sorted(new),"new_candidates_on_gap_dates":sorted(x for x in new if x[2] in scoped),
        "gap_reference_sessions":len(scoped),
        "annual_contains_all_known":parsed and bool(expected) and not missing,
        "candidate_identity_sha256":hashlib.sha256(a.a.enc(sorted(ids))).hexdigest(),
        "table_fields":[t.get("fields") for t in obj.get("tables",[obj]) if isinstance(t,dict)]
          if isinstance(obj.get("tables",[obj]),list) else [],
        "date_echo_verified":False,"gap_sessions_certified":0}

def run(root,supplement,parent,out,*,fetcher=fetch,pause=time.sleep):
    root,parent,out=map(lambda x:Path(x).absolute(),(root,parent,out))
    require(parent.parent==out.parent==root and out.name.startswith("v108b-reduction-annual-")
        and not out.exists() and not out.is_symlink()
        and not any(p._is_reparse(x) or not x.is_dir() or (x/".git").exists() for x in (root,*root.parents)),"PRIVATE_SCOPE")
    r=parent_gate(parent)
    cal,_=a.h.g.f.resolve_calendar(root,supplement)
    ids,records,_=a.replay(root,cal)
    gaps,months=a.gap_inventory(cal,records)
    require(gaps==r["gap_dates"] and months==r["gap_months"],"GAP_PARITY")
    old={x for x in ids if x[0]=="twse" and x[3]=="CAPITAL_REDUCTION"}
    require(len(old)==111 and len(gaps)==401 and all(x["market"]=="twse" and x["kind"]=="reduction" for x in gaps),"SCOPE_PIN")
    gap_dates={x["date"] for x in gaps}
    require(shutil.disk_usage(root).free>=1024**3,"FREE_DISK")
    out.mkdir(exist_ok=False)
    reports=[]
    attempts=0
    for lo,hi in PLAN:
        if attempts:pause(5)
        attempts+=1
        stem=str(lo.year)
        rec={"year":lo.year,"source":SOURCES["twse","reduction"],"start":lo.isoformat(),
            "end":hi.isoformat(),"params":parameters("twse",lo,hi)}
        try:
            raw=fetcher("twse","reduction",lo,hi)
            require(isinstance(raw,bytes) and 0<len(raw)<=MAX_BYTES,"RESPONSE_LIMIT")
            rec.update({"captured_at_utc":datetime.now(timezone.utc).isoformat(),
                "response_sha256":p.sha(raw),"bytes":len(raw)})
            path=out/(stem+".raw.json")
            with path.open("xb") as f:f.write(raw)
            p.write_json(out/(stem+".receipt.json"),rec)
            require(p.read_bounded(path,MAX_BYTES)==raw,"RAW_READBACK")
            try:
                result=profile(raw,lo,hi,old,gap_dates)
            except (ValueError,TypeError,KeyError,ArithmeticError) as ex:
                reports.append({**rec,"status":"SCHEMA_REVIEW_REQUIRED","error_type":type(ex).__name__})
            else:
                reports.append({**rec,"status":"PROFILED",**result})
            print(f"V108B {stem} {reports[-1]['status']} {reports[-1].get('parse_status','')}",flush=True)
        except (ValueError,OSError,requests.RequestException) as ex:
            reports.append({**rec,"status":"TRANSPORT_OR_STORAGE_BLOCKED","error_type":type(ex).__name__})
            break
    require(attempts==len(reports),"ATTEMPT_CONSERVATION")
    new={tuple(x) for row in reports for x in row.get("new_candidate_identities",[])}
    missing={tuple(x) for row in reports for x in row.get("known_not_reproduced",[])}
    report={"status":"V108B_REDUCTION_ANNUAL_PROBE_COMPLETE" if attempts==len(PLAN) and
            all(x["status"]=="PROFILED" for x in reports) else "V108B_REDUCTION_ANNUAL_PROBE_REVIEW",
        "parent_report_sha256":PARENT_SHA,"frozen_event_sha256":a.a.FINAL_HASH,
        "baseline_twse_reduction_identities":len(old),"baseline_gap_reference_sessions":len(gap_dates),
        "planned_requests":len(PLAN),"http_request_attempts":attempts,"results":reports,
        "new_candidate_identities":len(new),"known_not_reproduced":len(missing),
        "annual_windows_reproducing_known":sum(x.get("annual_contains_all_known",False) for x in reports),
        "gap_sessions_certified":0,"historical_coverage_verified":False,
        "historical_announcement_vintage_verified":False,"approved_total_return_rows":0,
        "approved_training_rows":0,"production_neon_writes":0,"line_messages_sent":0,
        "trade_authorized":False,"model_release":"BLOCKED","no_automatic_retries":True}
    p.write_json(out/"report.json",report)
    return report

def main():
    ap=argparse.ArgumentParser(description=__doc__)
    for n in ("root","parent","output"):ap.add_argument("--"+n,type=Path,required=True)
    ap.add_argument("--supplement",type=Path)
    ap.add_argument("--retrieve",action="store_true",required=True)
    args=ap.parse_args()
    r=run(args.root,args.supplement,args.parent,args.output)
    print(json.dumps(r,ensure_ascii=False,indent=2,allow_nan=False))
    print(args.output/"report.json")

if __name__=="__main__":main()
