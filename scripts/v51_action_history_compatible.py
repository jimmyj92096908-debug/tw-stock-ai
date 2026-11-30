"""Versioned TPEx lowercase success compatibility, offline candidate evidence only."""
import argparse
from collections import Counter,defaultdict
import hashlib
import json
from pathlib import Path
from scripts.v51_action_history_replay import replay,decode,expanded
from scripts.v51_action_history_pilot import inspect
from scripts.v51_research_snapshot import enc
from scripts.v51_issuer_depth import load_frozen_calendar

COMBINED_V1_HASH="1d7efa1e4bef53286a244d9ad53b7726f3ed74c021d682622c73615c9bda826c"
EXPECTED_RECOVERY={
    ("ex","2022-06"):120,("reduction","2022-06"):0,
    ("ex","2022-07"):230,("reduction","2022-07"):0,
    ("ex","2022-08"):152,("reduction","2022-08"):5}

def compatible(raw,target,old_status):
    m,k,a,b=target
    obj=decode(raw)
    if not isinstance(obj,dict):
        raise ValueError("RESPONSE_SCHEMA")
    # The source, exact request, raw hash and old report have already been
    # validated by replay_pair. Only this exact observed TPEx token is allowed.
    if m!="tpex" or old_status!="unverified_status" or obj.get("stat")!="ok":
        return None
    if not isinstance(obj.get("tables"),list):
        raise ValueError("TPEX_TABLE_SCHEMA")
    status,found,rows,outside=inspect(enc({**obj,"stat":"OK"}),m,k,a,b)
    if status not in ("parsed_nonempty","parsed_no_candidate") or outside:
        raise ValueError("TPEX_COMPATIBLE_SCOPE")
    return status,found,rows

def recover(root):
    staged={}
    values=defaultdict(set)
    hashes=[]
    def receive(target,raw,status):
        result=compatible(raw,target,status)
        if result is None:
            return
        m,k,a,b=target
        name=(k,a.isoformat()[:7])
        if name not in EXPECTED_RECOVERY or name in staged:
            raise ValueError("UNEXPECTED_RECOVERY_WINDOW")
        st,found,rows=result
        ids={x[0] for x in found}
        if len(ids)!=EXPECTED_RECOVERY[name]:
            raise ValueError("RECOVERY_COUNT_CHANGED")
        staged[name]={"market":m,"kind":k,"month":name[1],"status":st,"source_rows":rows,
                      "candidate_identities":len(ids)}
        hashes.append([m,k,a.isoformat(),hashlib.sha256(raw).hexdigest()])
        for identity,cash,shares in found:
            if identity[0]!="tpex":
                raise ValueError("RECOVERY_MARKET")
            values[identity].add((str(cash) if cash is not None else None,
                                  str(shares) if shares is not None else None))
    old,prior=replay(root,on_verified=receive)
    if (prior["combined_event_sha256"]!=COMBINED_V1_HASH or len(old)!=4440
        or set(staged)!=set(EXPECTED_RECOVERY) or len(values)!=507 or set(values)&set(old)
        or any(len(v)!=1 for v in values.values())):
        raise ValueError("RECOVERY_BASELINE_OR_CONFLICT")
    combined=sorted(set(old)|set(values))
    return combined,{"status":"TPEX_STATUS_COMPATIBILITY_REPLAY_COMPLETE",
        "verified_original_receipt_pairs":12,"prior_candidate_count":4440,
        "recovered_tpex_candidate_count":507,"combined_candidate_count":len(combined),
        "prior_candidate_sha256":COMBINED_V1_HASH,
        "recovered_candidate_sha256":hashlib.sha256(enc(sorted(values))).hexdigest(),
        "combined_candidate_sha256":hashlib.sha256(enc(combined)).hexdigest(),
        "recovered_raw_receipt_set_sha256":hashlib.sha256(enc(sorted(hashes))).hexdigest(),
        "recovered_windows":[v for _,v in sorted(staged.items())],
        "recovered_types":dict(Counter(t for m,s,d,t in values)),
        "remaining_unverified_status_windows":2,"empty_tables_not_proof_of_no_action":True,
        "original_payloads_unchanged":True,"source_specific_success_token":"ok",
        "receipt_hash_not_origin_authentication":True,"candidate_amounts_not_verified":True,
        "corporate_action_coverage_verified":False,"approved_total_return_rows":0,
        "approved_training_rows":0,"production_neon_writes":0,"line_messages_sent":0,
        "http_requests":0,"model_release":"BLOCKED"}

if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--root",type=Path,required=True)
    p.add_argument("--calendar-supplement",type=Path)
    p.add_argument("--vault",type=Path)
    a=p.parse_args()
    if bool(a.vault)!=bool(a.calendar_supplement):
        p.error("Supply both calendar and vault for optional expanded overlap")
    events,report=recover(a.root)
    print(json.dumps(report,indent=2,allow_nan=False),flush=True)
    if a.vault:
        from scripts.twse_archive_key_vault import load_archive_key_hex
        calendar=load_frozen_calendar(a.root,a.calendar_supplement)
        key=load_archive_key_hex(a.vault)
        try:
            print(json.dumps(expanded(a.root,calendar,key,events),indent=2,allow_nan=False))
        finally:
            del key
