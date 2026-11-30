"""Bounded TWSE full-month summer recovery and offline replay; no label approval."""
import argparse
from calendar import monthrange
from collections import Counter,defaultdict
from datetime import date
import hashlib
import json
from pathlib import Path
import time
from scripts.v51_action_history_pilot import pilot,fetch,inspect
from scripts.v51_action_history_compatible import recover
from scripts.v51_action_history_replay import read,decode,replay_pair
from scripts.v51_cash_action_evidence import collect
from scripts.v51_cash_gap_diagnostics import period_report
from scripts.v51_issuer_depth import load_frozen_calendar,EXPECTED_HASH
from scripts.v51_archive_reconcile import _is_reparse
from scripts.v51_research_snapshot import enc

OUTPUT="v51-action-history-summer-2023-2026-01"
PRIOR_HASH="288ffe62430cbbe20ffefb825630607ce50662bd77357de2309ff062bdc79546"

def plan():
    return [("twse",kind,date(y,m,1),date(y,m,monthrange(y,m)[1]))
            for y in range(2023,2027) for m in (6,7,8) for kind in ("ex","reduction")]

def baseline(root,calendar):
    events,proof=recover(root)
    if (len(events)!=4947 or proof["combined_candidate_sha256"]!=PRIOR_HASH
        or hashlib.sha256(enc(sorted(events))).hexdigest()!=PRIOR_HASH):
        raise ValueError("PINNED_PRIOR")
    records=[]
    collect(root,on_period=lambda *r:records.append(r))
    if len(records)!=102:
        raise ValueError("ORIGINAL_RECEIPTS")
    days=[date.fromisoformat(d) for d in calendar]
    for m,k,a,b in plan():
        scoped=[d for d in days if a<=d<=b]
        if not scoped or all(any((m,k)==(rm,rk) and ra<=d<=rb and st=="parsed_in_period"
                                 for rm,rk,ra,rb,st in records) for d in scoped):
            raise ValueError("TARGET_NOT_A_GAP")
    # Previous pilot receipts are independently replayed, including the two
    # parsed empty TPEx reduction responses. They do not prove event coverage.
    for m in ("twse","tpex"):
        for k in ("ex","reduction"):
            for month in (6,7,8):
                a,b=date(2022,month,1),date(2022,month,monthrange(2022,month)[1])
                st="no_parseable_table" if m=="twse" and k=="reduction" and month in (6,7) else "parsed_in_period"
                records.append((m,k,a,b,st))
    return set(events),records

def replay_batch(root,old,records,calendar,*,targets=None,output=OUTPUT,on_events=None,inspector=inspect):
    folder=Path(root)/output
    if not folder.is_dir() or _is_reparse(folder):
        raise ValueError("BATCH_DIRECTORY")
    report=decode(read(folder/"report.json",1_000_000))
    targets=plan() if targets is None else list(targets)
    if not 0<len(targets)<=24 or len(set(targets))!=len(targets):
        raise ValueError("TARGET_LIMIT")
    if not isinstance(report,dict) or report.get("status")!="ACTION_HISTORY_PILOT_ATTEMPTS_COMPLETE" or report.get("http_request_attempts")!=len(targets):
        raise ValueError("BATCH_INCOMPLETE")
    evidence=report.get("receipt_evidence")
    if not isinstance(evidence,list) or len(evidence)!=len(targets):
        raise ValueError("RECEIPT_COUNT")
    values=defaultdict(set)
    outcomes=Counter()
    windows=[]
    for target,e in zip(targets,evidence):
        found,d=replay_pair(folder,target,e,inspector=inspector)
        m,k,a,b=target
        st=d["original_status"]
        outcomes[st]+=1
        records.append((m,k,a,b,"parsed_in_period" if st in ("parsed_nonempty","parsed_no_candidate") else "unverified"))
        windows.append({"market":m,"kind":k,"month":a.isoformat()[:7],"status":st,
                        "candidate_occurrences":len(found)})
        for identity,cash,shares in found:
            values[identity].add((str(cash) if cash is not None else None,str(shares) if shares is not None else None))
    ids=set(values)
    digest=hashlib.sha256(enc(sorted(ids))).hexdigest()
    new=ids-old
    conflicts=sum(len(v)>1 for v in values.values())
    expected={"outcomes":dict(outcomes),"candidate_identities":len(ids),
        "new_candidate_identities":len(new),"duplicate_baseline_identities":len(ids&old),
        "candidate_amount_field_disagreements":conflicts,"candidate_identity_sha256":digest}
    if any(report.get(k)!=v for k,v in expected.items()):
        raise ValueError("REPLAY_REPORT_MISMATCH")
    # A union is merely an identity inventory; no economic values are merged.
    types=defaultdict(set)
    for m,s,d,t in old|ids:
        types[m,s,d].add(t)
    combined=sorted(old|ids)
    if on_events is not None:
        on_events(tuple(combined))
    return {"status":"TWSE_SUMMER_EXPANSION_REPLAY_COMPLETE","receipt_pairs_verified":len(targets),
            "prior_candidate_count":len(old),**expected,"combined_candidate_count":len(combined),
            "combined_candidate_sha256":hashlib.sha256(enc(combined)).hexdigest(),
            "new_candidates_by_type":dict(Counter(t for m,s,d,t in new)),
            "multiple_candidate_types_same_market_issuer_date":sum(len(v)>1 for v in types.values()),
            "windows":windows,"reference_session_windows":period_report(calendar,records),
            "reference_sha256":EXPECTED_HASH,"identity_union_only":True,
            "amounts_not_compared_to_prior_receipts":True,"candidate_amounts_not_verified":True,
            "parsed_windows_not_proof_of_coverage":True,"empty_tables_not_proof_of_no_action":True,
            "receipt_hash_not_origin_authentication":True,"corporate_action_coverage_verified":False,
            "approved_training_rows":0,"approved_total_return_rows":0,"production_neon_writes":0,
            "line_messages_sent":0,"http_requests":0,"model_release":"BLOCKED"}

def run(root,calendar,retrieve,*,fetcher=fetch,pause=time.sleep,baseline_reader=baseline):
    old,records=baseline_reader(root,calendar)
    if retrieve:
        result=pilot(root,fetcher=fetcher,pause=pause,baseline_reader=lambda *_:old,
                     targets=plan(),output=OUTPUT)
        print(json.dumps(result,indent=2,allow_nan=False),flush=True)
        if result["status"]!="ACTION_HISTORY_PILOT_ATTEMPTS_COMPLETE":
            raise ValueError("PARTIAL_BATCH_PRESERVED")
    return replay_batch(root,old,list(records),calendar)

if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--root",type=Path,required=True)
    p.add_argument("--calendar-supplement",type=Path,required=True)
    p.add_argument("--retrieve",action="store_true")
    a=p.parse_args()
    print(json.dumps(run(a.root,load_frozen_calendar(a.root,a.calendar_supplement),a.retrieve),
                     indent=2,allow_nan=False))
