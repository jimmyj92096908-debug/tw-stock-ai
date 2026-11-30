"""Offline authenticated-by-hash pilot replay and expanded candidate overlap."""
import argparse
from collections import Counter,defaultdict
import hashlib
import json
from pathlib import Path
from scripts.v51_action_history_pilot import (plan,parameters,inspect,baseline,SOURCES,
    OUTPUT as PILOT_FOLDER,MAX_BYTES)
from scripts.v51_archive_reconcile import _is_reparse
from scripts.v51_action_path_overlap import (Overlap,analyze,EXPECTED_PATH_HASHES,NAME,
    BASELINE,OUTPUT,EXPECTED,SNAPSHOT_HASH,FACTOR_HASH,EXPECTED_HASH)
from scripts.v51_research_snapshot import enc
from scripts.v51_cash_action_evidence import EVENT_HASH
from scripts.v51_issuer_depth import load_frozen_calendar

PILOT_HASH="8f814b5d1685acec134fd44d51db3d5332c76cd2884fcbc399930448bcca64bc"
EXPECTED_OUTCOMES={"unverified_status":8,"parsed_nonempty":4}
EXPECTED_TYPES={"CAPITAL_REDUCTION":3,"CASH_DIVIDEND_CANDIDATE":644,"MIXED_OR_UNKNOWN":47,"RIGHTS_CANDIDATE":22}

def read(path,limit):
    if not path.is_file() or _is_reparse(path) or not 0<path.stat().st_size<=limit:
        raise ValueError("UNSAFE_EVIDENCE")
    b=path.read_bytes()
    if not 0<len(b)<=limit:
        raise ValueError("EVIDENCE_SIZE")
    return b

def decode(raw):
    return json.loads(raw.decode("utf-8-sig"),parse_constant=lambda _: (_ for _ in ()).throw(ValueError("NONFINITE")))

def replay_pair(folder,target,evidence,*,on_verified=None,inspector=inspect):
    m,k,a,b=target
    stem=f"{m}-{k}-{a.isoformat()[:7]}"
    raw=read(folder/(stem+".response.json"),MAX_BYTES)
    receipt=decode(read(folder/(stem+".receipt.json"),65536))
    required={"market":m,"kind":k,"source":SOURCES[m,k],"start":a.isoformat(),"end":b.isoformat(),
              "params":parameters(m,a,b),"research_only":True,"response_sha256":hashlib.sha256(raw).hexdigest()}
    if not isinstance(receipt,dict) or any(receipt.get(key)!=value for key,value in required.items()):
        raise ValueError("RECEIPT_MISMATCH")
    if any(evidence.get(key)!=value for key,value in receipt.items()):
        raise ValueError("REPORT_RECEIPT_MISMATCH")
    status,found,n,outside=inspector(raw,m,k,a,b)
    if any(evidence.get(key)!=value for key,value in {"status":status,"source_rows":n,
          "outside_rows":outside,"candidate_occurrences":len(found)}.items()):
        raise ValueError("REPLAY_MISMATCH")
    obj=decode(raw)
    stat=obj.get("stat")
    # Diagnostic only: reveal bounded status text and test structure independently.
    # Never admit records from a response that failed the original status rule.
    diagnostic={"market":m,"kind":k,"month":a.isoformat()[:7],"original_status":status,
                "stat_text":stat[:100] if isinstance(stat,str) else None,
                "stat_type":type(stat).__name__,"top_level_keys":sorted(obj)[:25],
                "quarantined_structural_candidates":0}
    if status=="unverified_status":
        try:
            st,provisional,rows,out=inspect(enc({**obj,"stat":"OK"}),m,k,a,b)
            diagnostic.update({"structure_only_status":st,"structure_only_rows":rows,
                               "structure_only_outside_rows":out,
                               "quarantined_structural_candidates":len({x[0] for x in provisional})})
        except (ValueError,TypeError,ArithmeticError):
            diagnostic["structure_only_status"]="blocked"
    if on_verified is not None:
        on_verified(target,raw,status)
    return found,diagnostic

def replay(root,*,on_verified=None):
    root=Path(root)
    if not root.is_dir() or _is_reparse(root):
        raise ValueError("ROOT")
    folder=root/PILOT_FOLDER
    if not folder.is_dir() or _is_reparse(folder):
        raise ValueError("PILOT_DIRECTORY")
    targets=plan()
    old=baseline(root,targets)
    report=decode(read(folder/"report.json",1_000_000))
    if not isinstance(report,dict) or report.get("status")!="ACTION_HISTORY_PILOT_ATTEMPTS_COMPLETE" or report.get("http_request_attempts")!=12:
        raise ValueError("PILOT_REPORT")
    evidence=report.get("receipt_evidence")
    if not isinstance(evidence,list) or len(evidence)!=len(targets):
        raise ValueError("PILOT_EVIDENCE_COUNT")
    events=defaultdict(set)
    diagnostics=[]
    for target,record in zip(targets,evidence):
        if not isinstance(record,dict):
            raise ValueError("EVIDENCE_RECORD")
        found,diagnostic=replay_pair(folder,target,record,on_verified=on_verified)
        diagnostics.append(diagnostic)
        for identity,cash,shares in found:
            events[identity].add((str(cash) if cash is not None else None,str(shares) if shares is not None else None))
    digest=hashlib.sha256(enc(sorted(events))).hexdigest()
    outcomes=dict(Counter(d["original_status"] for d in diagnostics))
    types=dict(Counter(t for m,s,d,t in events))
    if (len(old)!=3724 or len(events)!=716 or set(events)&old or digest!=PILOT_HASH
        or report.get("candidate_identity_sha256")!=digest or outcomes!=EXPECTED_OUTCOMES
        or types!=EXPECTED_TYPES or any(m!="twse" for m,s,d,t in events)
        or any(len(v)!=1 for v in events.values())):
        raise ValueError("PINNED_PILOT_CHANGED")
    combined=sorted(old|set(events))
    return combined,{"status":"ACTION_HISTORY_REPLAY_COMPLETE","receipt_pairs_verified":12,
            "original_event_count":len(old),"pilot_event_count":len(events),"combined_candidate_count":len(combined),
            "original_event_sha256":EVENT_HASH,"pilot_event_sha256":digest,
            "combined_event_sha256":hashlib.sha256(enc(combined)).hexdigest(),"outcomes":outcomes,
            "status_and_structure_diagnostics":diagnostics,
            "quarantined_events_not_admitted":True,"new_candidate_amounts_not_verified":True,
            "receipt_hash_not_origin_authentication":True,"corporate_action_coverage_verified":False,
            "approved_total_return_rows":0,"approved_training_rows":0,"http_requests":0,
            "production_neon_writes":0,"line_messages_sent":0,"model_release":"BLOCKED"}

def expanded(root,calendar,key,events):
    result=analyze(root/NAME,root/OUTPUT,key,calendar,BASELINE,SNAPSHOT_HASH,EXPECTED,FACTOR_HASH,
                   acc=Overlap(calendar,events))
    if result["raw_path_rational_digest"]!=EXPECTED_PATH_HASHES:
        raise ValueError("PINNED_PATH")
    return {**result,"status":"EXPANDED_OBSERVED_ACTION_OVERLAP_COMPLETE",
            "reference_sha256":EXPECTED_HASH,"no_observed_event_not_action_free":True,
            "event_amounts_not_used":True,"future_action_flags_not_model_features":True}

if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--root",type=Path,required=True)
    p.add_argument("--calendar-supplement",type=Path)
    p.add_argument("--vault",type=Path)
    a=p.parse_args()
    if bool(a.vault)!=bool(a.calendar_supplement):
        p.error("Supply both calendar and vault for optional expanded overlap")
    events,result=replay(a.root)
    print(json.dumps(result,indent=2,ensure_ascii=True,allow_nan=False),flush=True)
    if a.vault:
        from scripts.twse_archive_key_vault import load_archive_key_hex
        calendar=load_frozen_calendar(a.root,a.calendar_supplement)
        key=load_archive_key_hex(a.vault)
        try:
            print(json.dumps(expanded(a.root,calendar,key,events),indent=2,allow_nan=False))
        finally:
            del key
