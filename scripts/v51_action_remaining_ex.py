"""Recover remaining TWSE ex-right/dividend months in two bounded owner-run batches."""
import argparse
from calendar import monthrange
from datetime import date
import hashlib
import json
from pathlib import Path
import time
from scripts.v51_action_history_pilot import pilot,fetch
from scripts.v51_action_summer_expansion import baseline,replay_batch
from scripts.v51_issuer_depth import load_frozen_calendar
from scripts.v51_research_snapshot import enc

PRIOR_HASH="90df1724ed383884ee8df73383488369a8eed0a0ffd14f8f61c81d7101ff718c"
SUMMER_HASH="479298fe6252e6f87cf4ebe543448f49c556c4feefc6f2fcb23260ee953d0909"
START=date(2021,11,23)
END=date(2026,11,27)

def plan(batch):
    if batch not in (1,2):
        raise ValueError("BATCH")
    targets=[]
    for y in range(2026,2020,-1):
        for m in range(12,0,-1):
            a=max(START,date(y,m,1))
            b=min(END,date(y,m,monthrange(y,m)[1]))
            if a>b or m in (6,7,8):
                continue
            targets.append(("twse","ex",a,b))
    if len(targets)!=46:
        raise ValueError("PLAN_SIZE")
    return targets[(batch-1)*23:batch*23]

def output(batch):
    if batch not in (1,2):
        raise ValueError("BATCH")
    return f"v51-action-twse-ex-remaining-{batch:02d}"

def prior(root,calendar):
    old,records=baseline(root,calendar)
    combined=[]
    proof=replay_batch(root,old,records,calendar,on_events=combined.extend)
    if (len(combined)!=7182 or proof["combined_candidate_sha256"]!=PRIOR_HASH
        or proof["candidate_identity_sha256"]!=SUMMER_HASH or proof["receipt_pairs_verified"]!=24
        or proof["new_candidate_identities"]!=2235 or proof["duplicate_baseline_identities"]!=648
        or proof["outcomes"]!={"parsed_nonempty":19,"unverified_status":5}
        or hashlib.sha256(enc(sorted(combined))).hexdigest()!=PRIOR_HASH):
        raise ValueError("PINNED_SUMMER_BASELINE")
    return set(combined),records

def replay(root,calendar,old,records,batch):
    combined=[]
    proof=replay_batch(root,old,records,calendar,targets=plan(batch),
                      output=output(batch),on_events=combined.extend)
    if len(combined)!=proof["combined_candidate_count"]:
        raise ValueError("COMBINED_COUNT")
    proof["status"]="TWSE_REMAINING_EX_REPLAY_COMPLETE"
    proof["batch"]=batch
    proof["reduction_not_recovered_by_this_batch"]=True
    return set(combined),proof

def run(root,calendar,batch,retrieve,*,fetcher=fetch,pause=time.sleep,baseline_reader=prior):
    targets=plan(batch)
    old,records=baseline_reader(root,calendar)
    if batch==2:
        old,_=replay(root,calendar,old,records,1)
    if retrieve:
        # Every target must still have at least one unrequested reference day;
        # full-month retrieval intentionally overlaps older partial receipts.
        days=[date.fromisoformat(d) for d in calendar]
        for m,k,a,b in targets:
            if not any(a<=d<=b and not any((m,k)==(rm,rk) and ra<=d<=rb
                for rm,rk,ra,rb,st in records) for d in days):
                raise ValueError("TARGET_NO_UNREQUESTED_SESSION")
        result=pilot(root,fetcher=fetcher,pause=pause,baseline_reader=lambda *_:old,
                     targets=targets,output=output(batch))
        print(json.dumps(result,indent=2,allow_nan=False),flush=True)
        if result["status"]!="ACTION_HISTORY_PILOT_ATTEMPTS_COMPLETE":
            raise ValueError("PARTIAL_BATCH_PRESERVED")
    _,proof=replay(root,calendar,old,records,batch)
    return proof

if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--root",type=Path,required=True)
    p.add_argument("--calendar-supplement",type=Path,required=True)
    p.add_argument("--batch",type=int,choices=(1,2),required=True)
    p.add_argument("--retrieve",action="store_true")
    a=p.parse_args()
    print(json.dumps(run(a.root,load_frozen_calendar(a.root,a.calendar_supplement),a.batch,a.retrieve),
                     indent=2,allow_nan=False))
