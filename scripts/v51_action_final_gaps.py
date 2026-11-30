"""Complete remaining requested action windows, without inferring missing events."""
import argparse
from calendar import monthrange
from datetime import date
import hashlib
import json
from pathlib import Path
import time
from scripts.v51_action_history_pilot import pilot,fetch,inspect
from scripts.v51_action_history_compatible import compatible
from scripts.v51_action_summer_expansion import replay_batch
from scripts.v51_action_remaining_ex import prior,replay,plan as ex_plan
from scripts.v51_issuer_depth import load_frozen_calendar
from scripts.v51_research_snapshot import enc

BASE_HASH="902fc4cde7da739e33431a1416e568d77a5c499cb44a1356f60158175bd32a77"
BATCH_HASHES=("4b7e0ddac6130f68a2f2b0ffdbd996906bd3be89faf048dc5fd516b0d1db178d",BASE_HASH)
SOURCE_HASHES=("9320f3092a0c890e9954e0241478e4a1d4cf93495512c6fdccb151528c51c7ef",
               "d067ca99a7a888f73a15afd73e64b46470180a7797a4ab4186ba01bb5310d4bc")

def plan(batch):
    if batch==1:
        periods=[(date(2021,11,23),date(2021,11,30)),(date(2021,12,1),date(2021,12,31))]
        periods.extend((date(2022,m,1),date(2022,m,monthrange(2022,m)[1]))
                       for m in range(1,13) if m not in (6,7,8))
        periods.append((date(2026,11,21),date(2026,11,27)))
        return [("tpex",k,a,b) for a,b in periods for k in ("ex","reduction")]
    if batch in (2,3):
        return [(m,"reduction",a,b) for m,k,a,b in ex_plan(batch-1)]
    raise ValueError("BATCH")

def output(batch):
    if batch not in (1,2,3):
        raise ValueError("BATCH")
    return f"v51-action-final-gap-{batch:02d}"

def inspect_new(raw,m,k,a,b):
    status,found,n,outside=inspect(raw,m,k,a,b)
    result=compatible(raw,(m,k,a,b),status)
    if result is None:
        return status,found,n,outside
    st,events,rows=result
    return st,events,rows,0

def baseline(root,calendar):
    old,records=prior(root,calendar)
    for i in (1,2):
        old,proof=replay(root,calendar,old,records,i)
        if (proof["combined_candidate_sha256"]!=BATCH_HASHES[i-1]
            or proof["candidate_identity_sha256"]!=SOURCE_HASHES[i-1]
            or proof["combined_candidate_count"]!=(7571,7947)[i-1]
            or proof["new_candidate_identities"]!=(389,376)[i-1]
            or proof["outcomes"]!={"parsed_nonempty":23}):
            raise ValueError("PINNED_EX_BATCH")
    if len(old)!=7947 or hashlib.sha256(enc(sorted(old))).hexdigest()!=BASE_HASH:
        raise ValueError("PINNED_BASE")
    return old,records

def replay_new(root,calendar,old,records,batch):
    combined=[]
    proof=replay_batch(root,old,records,calendar,targets=plan(batch),output=output(batch),
                       on_events=combined.extend,inspector=inspect_new)
    proof["status"]="FINAL_ACTION_GAP_BATCH_REPLAY_COMPLETE"
    proof["batch"]=batch
    proof["source_specific_tpex_lowercase_ok"]=True
    proof["twse_no_data_not_admitted_as_parsed"]=True
    return set(combined),proof

def run(root,calendar,batch,retrieve,*,fetcher=fetch,pause=time.sleep,baseline_reader=baseline):
    targets=plan(batch)
    old,records=baseline_reader(root,calendar)
    for i in range(1,batch):
        old,_=replay_new(root,calendar,old,records,i)
    if retrieve:
        days=[date.fromisoformat(d) for d in calendar]
        for m,k,a,b in targets:
            if not any(a<=d<=b and not any((m,k)==(rm,rk) and ra<=d<=rb
                for rm,rk,ra,rb,st in records) for d in days):
                raise ValueError("TARGET_NO_UNREQUESTED_SESSION")
        result=pilot(root,fetcher=fetcher,pause=pause,baseline_reader=lambda *_:old,
                     targets=targets,output=output(batch),inspector=inspect_new)
        print(json.dumps(result,indent=2,allow_nan=False),flush=True)
        if result["status"]!="ACTION_HISTORY_PILOT_ATTEMPTS_COMPLETE":
            raise ValueError("PARTIAL_BATCH_PRESERVED")
    _,proof=replay_new(root,calendar,old,records,batch)
    if batch==3:
        for m in ("twse","tpex"):
            for k in ("ex","reduction"):
                if proof["reference_session_windows"][m][k]["reference_session_counts"].get("not_in_requested_window",0):
                    raise ValueError("REMAINING_UNREQUESTED_REFERENCE_SESSION")
    return proof

if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--root",type=Path,required=True)
    p.add_argument("--calendar-supplement",type=Path,required=True)
    p.add_argument("--batch",type=int,choices=(1,2,3),required=True)
    p.add_argument("--retrieve",action="store_true")
    a=p.parse_args()
    print(json.dumps(run(a.root,load_frozen_calendar(a.root,a.calendar_supplement),a.batch,a.retrieve),
                     indent=2,allow_nan=False))
