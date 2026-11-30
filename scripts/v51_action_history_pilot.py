"""Bounded owner-run historical action retrieval, isolated raw evidence only."""
import argparse
from calendar import monthrange
from collections import Counter,defaultdict
from datetime import date,datetime,timezone
import hashlib
import json
from pathlib import Path
import re
import time
import requests
from scripts.v51_action_receipt_review import (
    audit,tables,event,choose,CODES,EX_DATES,RED_DATES,_parse_official_event_date)
from scripts.v51_cash_action_evidence import EVENT_HASH,collect
from scripts.v51_research_snapshot import enc
from scripts.v51_archive_reconcile import _is_reparse
from src.corporate_actions_data import TWSE_EX_URL,TWSE_REDUCTION_URL,TPEX_EX_URL,TPEX_REDUCTION_URL

SOURCES={("twse","ex"):TWSE_EX_URL,("twse","reduction"):TWSE_REDUCTION_URL,
         ("tpex","ex"):TPEX_EX_URL,("tpex","reduction"):TPEX_REDUCTION_URL}
MONTHS=(6,7,8)
MAX_BYTES=4_000_000
OUTPUT="v51-action-history-pilot-2022-summer-01"

def plan():
    return [(m,k,date(2022,month,1),date(2022,month,monthrange(2022,month)[1]))
            for month in MONTHS for m,k in sorted(SOURCES)]

def parameters(m,a,b):
    fmt="%Y%m%d" if m=="twse" else "%Y/%m/%d"
    return {"startDate":a.strftime(fmt),"endDate":b.strftime(fmt),"response":"json"}

def fetch(m,k,a,b):
    with requests.get(SOURCES[m,k],params=parameters(m,a,b),
        headers={"Accept":"application/json","User-Agent":"TwStockResearch/1.0"},
        timeout=(10,35),stream=True,allow_redirects=False) as r:
        if r.status_code!=200:
            raise ValueError("HTTP_STATUS")
        data=bytearray()
        for chunk in r.iter_content(65536):
            data.extend(chunk)
            if len(data)>MAX_BYTES:
                raise ValueError("RESPONSE_LIMIT")
    return bytes(data)

def inspect(raw,m,k,a,b):
    if not isinstance(raw,bytes) or not 0<len(raw)<=MAX_BYTES:
        raise ValueError("RESPONSE_LIMIT")
    obj=json.loads(raw.decode("utf-8-sig"),parse_constant=lambda _: (_ for _ in ()).throw(ValueError("NONFINITE")))
    if not isinstance(obj,dict):
        raise ValueError("RESPONSE_SCHEMA")
    if obj.get("stat")!="OK":
        return "unverified_status",[],0,0
    try:
        rows=tables(obj,k)
    except ValueError:
        return "unverified_table",[],0,0
    found=[]
    outside=0
    for row in rows:
        s=str(choose(row,CODES) or "").strip()
        if not re.fullmatch(r"[1-9][0-9]{3}",s):
            continue
        d=_parse_official_event_date(choose(row,EX_DATES if k=="ex" else RED_DATES),
                                     market=m,kind=k,symbol=s)
        if not a<=d<=b:
            outside+=1
            continue
        e=event(row,m,k)
        if e is not None:
            found.append(e)
    if outside:
        return "outside_requested_period",[],len(rows),outside
    return ("parsed_nonempty" if found else "parsed_no_candidate"),found,len(rows),0

def baseline(root,targets):
    identities=[]
    audit(root,on_events=identities.extend)
    if hashlib.sha256(enc(sorted(identities))).hexdigest()!=EVENT_HASH:
        raise ValueError("BASELINE_CHANGED")
    records=[]
    collect(root,on_period=lambda *r:records.append(r))
    if len(records)!=102:
        raise ValueError("BASELINE_RECEIPTS_CHANGED")
    for m,k,a,b in targets:
        if any((m,k)==(rm,rk) and max(a,ra)<=min(b,rb) for rm,rk,ra,rb,_ in records):
            raise ValueError("TARGET_ALREADY_REQUESTED_IN_BASELINE")
    return set(identities)

def pilot(root,*,fetcher=fetch,pause=time.sleep,baseline_reader=baseline,targets=None,output=OUTPUT,inspector=inspect):
    root=Path(root)
    if not root.is_dir() or _is_reparse(root):
        raise ValueError("ROOT")
    targets=plan() if targets is None else list(targets)
    if not 0<len(targets)<=24 or len(set(targets))!=len(targets):
        raise ValueError("TARGET_LIMIT")
    if output not in (OUTPUT,"v51-action-history-summer-2023-2026-01",
                      "v51-action-twse-ex-remaining-01","v51-action-twse-ex-remaining-02",
                      "v51-action-final-gap-01","v51-action-final-gap-02","v51-action-final-gap-03"):
        raise ValueError("OUTPUT_SCOPE")
    old=baseline_reader(root,targets)
    dest=root/output
    dest.mkdir(exist_ok=False)
    count=Counter()
    events=defaultdict(set)
    evidence=[]
    attempted=0
    for m,k,a,b in targets:
        if attempted:
            pause(4)
        attempted+=1
        stem=f"{m}-{k}-{a.isoformat()[:7]}"
        try:
            raw=fetcher(m,k,a,b)
            if not isinstance(raw,bytes) or not 0<len(raw)<=MAX_BYTES:
                raise ValueError("RESPONSE_LIMIT")
            h=hashlib.sha256(raw).hexdigest()
            path=dest/(stem+".response.json")
            with path.open("xb") as f:
                f.write(raw)
            receipt={"market":m,"kind":k,"source":SOURCES[m,k],
                     "start":a.isoformat(),"end":b.isoformat(),"params":parameters(m,a,b),
                     "captured_at_utc":datetime.now(timezone.utc).isoformat(),
                     "response_sha256":h,"research_only":True}
            rp=dest/(stem+".receipt.json")
            with rp.open("x",encoding="utf-8") as f:
                json.dump(receipt,f,ensure_ascii=True)
            raw2=path.read_bytes()
            if hashlib.sha256(raw2).hexdigest()!=h or json.loads(rp.read_text(encoding="utf-8"))!=receipt:
                raise ValueError("READBACK")
            status,found,n,outside=inspector(raw2,m,k,a,b)
            for identity,cash,shares in found:
                events[identity].add((str(cash) if cash is not None else None,
                                      str(shares) if shares is not None else None))
            evidence.append({**receipt,"status":status,"source_rows":n,"outside_rows":outside,
                             "candidate_occurrences":len(found)})
            count[status]+=1
            print(f"ACTION {attempted}/{len(targets)} {stem} {status} candidates={len(found)}",flush=True)
        except (ValueError,TypeError,OSError,ArithmeticError,requests.RequestException) as e:
            count["blocked"]+=1
            evidence.append({"market":m,"kind":k,"start":a.isoformat(),"end":b.isoformat(),
                             "status":"blocked","error_type":type(e).__name__})
            break
    if sum(count.values())!=attempted:
        raise ValueError("REQUEST_CONSERVATION")
    new=set(events)-old
    report={"status":"ACTION_HISTORY_PILOT_ATTEMPTS_COMPLETE" if attempted==len(targets) and not count["blocked"]
                      else "ACTION_HISTORY_PILOT_PARTIAL",
            "planned_requests":len(targets),"http_request_attempts":attempted,
            "outcomes":dict(count),"candidate_identities":len(events),
            "new_candidate_identities":len(new),
            "duplicate_baseline_identities":len(set(events)&old),
            "new_candidates_by_market_type":[{"market":m,"type":t,"count":n}
                for (m,t),n in sorted(Counter((m,t) for m,s,d,t in new).items())],
            "candidate_amount_field_disagreements":sum(len(v)>1 for v in events.values()),
            "candidate_identity_sha256":hashlib.sha256(enc(sorted(events))).hexdigest(),
            "original_event_baseline_unchanged":True,"no_candidate_not_proof_of_no_action":True,
            "requested_period_not_proof_of_coverage":True,"historical_announcement_vintage_verified":False,
            "corporate_action_coverage_verified":False,"approved_total_return_rows":0,
            "approved_training_rows":0,"production_neon_writes":0,"line_messages_sent":0,"model_release":"BLOCKED"}
    with (dest/"report.json").open("x",encoding="utf-8") as f:
        json.dump({**report,"receipt_evidence":evidence},f,indent=2,ensure_ascii=True)
    return report

if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--root",type=Path,required=True)
    p.add_argument("--retrieve-pilot",action="store_true",required=True)
    a=p.parse_args()
    print(json.dumps(pilot(a.root),indent=2,allow_nan=False))
