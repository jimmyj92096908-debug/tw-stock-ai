"""Offline full receipt economic reconciliation and strict cash path scenarios."""
import argparse
from collections import Counter,defaultdict
import hashlib
import json
from pathlib import Path
from scripts.v51_action_final_gaps import baseline,replay_new,plan as gap_plan,output as gap_output,inspect_new
from scripts.v51_action_remaining_ex import plan as ex_plan,output as ex_output
from scripts.v51_action_summer_expansion import plan as summer_plan,OUTPUT as SUMMER_OUTPUT
from scripts.v51_action_history_pilot import plan as pilot_plan,OUTPUT as PILOT_OUTPUT,inspect
from scripts.v51_action_history_compatible import compatible
from scripts.v51_action_history_replay import replay_pair,read,decode
from scripts.v51_action_receipt_review import tables,event,choose,CODES,EX_DATES,_parse_official_event_date
from scripts.v51_cash_action_evidence import collect,economics,reconcile
from scripts.v51_cash_return_scenario import CashPaths,CASH_TYPE
from scripts.v51_raw_label_readiness import analyze,FACTOR_HASH
from scripts.v51_action_path_overlap import EXPECTED_PATH_HASHES
from scripts.v51_research_snapshot import verify,NAME,BASELINE,enc
from scripts.v51_raw_factor_snapshot import OUTPUT,EXPECTED
from scripts.v51_technical_research import SNAPSHOT_HASH
from scripts.v51_issuer_depth import load_frozen_calendar,EXPECTED_HASH
from scripts.v51_archive_reconcile import _is_reparse

FINAL_HASH="3064c5449b79c2348ba563eb9a1c5c7a30d479b59ddc917618969d3e488c78f7"
PINNED=(
    (8143,196,"36bbc8ca32d85e245464cce598e733f73fbc887aaa7000abcbcebe0b15cec41d","d8e2c3a59f50b70291f5b6fb3baf12c60336f493cb59c90ddc9c67e623c54cf4"),
    (8170,27,"26efbe3fb40c6a53bd1424b938d12403f526401c1d2531288bbb6e9918f2363f","61ca1e90477f294eaa1d407704fdab2b41ac52989b6635d5f88beb4fce40ed3c"),
    (8223,53,FINAL_HASH,"7a0e234613192bf50a978e07b3c6ba3f764c7f10e99405f5a3f72d474d70031a"))

def frozen_events(root,calendar):
    old,records=baseline(root,calendar)
    for i,(n,new,h,source_h) in enumerate(PINNED,1):
        old,proof=replay_new(root,calendar,old,records,i)
        if (len(old)!=n or proof["new_candidate_identities"]!=new
            or proof["combined_candidate_sha256"]!=h or proof["candidate_identity_sha256"]!=source_h):
            raise ValueError("PINNED_FINAL_BATCH")
    if hashlib.sha256(enc(sorted(old))).hexdigest()!=FINAL_HASH:
        raise ValueError("FINAL_EVENT_DIGEST")
    expected={("twse","ex"):1216,("twse","reduction"):815,("tpex","ex"):1216,("tpex","reduction"):1216}
    for (m,k),n in expected.items():
        c=proof["reference_session_windows"][m][k]["reference_session_counts"]
        if c.get("parsed_in_period")!=n or c.get("not_in_requested_window",0)!=0:
            raise ValueError("FINAL_PERIOD_COUNTS")
    return old,proof["reference_session_windows"]

def cash_rows(raw,target,admitted):
    """Extract economics only for identities admitted by the exact inspector."""
    m,k,a,b=target
    if k!="ex":
        return []
    eligible={e[0] for e in admitted if e[0][3]==CASH_TYPE}
    if not eligible:
        return []
    result=[]
    for row in tables(decode(raw),k):
        e=event(row,m,k)
        if e is None or e[0] not in eligible:
            continue
        if not a.isoformat()<=e[0][2]<=b.isoformat():
            raise ValueError("CASH_OUTSIDE_PERIOD")
        result.append((e[0],economics(row)))
    if {i for i,v in result}!=eligible:
        raise ValueError("CASH_IDENTITY_CONSERVATION")
    return result

def batches():
    return [(PILOT_OUTPUT,pilot_plan(),inspect,True),(SUMMER_OUTPUT,summer_plan(),inspect,False)]+[
        (ex_output(i),ex_plan(i),inspect,False) for i in (1,2)]+[
        (gap_output(i),gap_plan(i),inspect_new,False) for i in (1,2,3)]

def collect_expanded(root,events,*,on_action_row=None):
    root=Path(root)
    original,_=collect(root,on_action_row=on_action_row)
    cash={e for e in events if e[3]==CASH_TYPE}
    if not set(original)<=cash:
        raise ValueError("ORIGINAL_CASH_SCOPE")
    candidates=defaultdict(set,{k:set(v) for k,v in original.items()})
    new_cash=set()
    count=0
    missing_status=Counter()
    for name,targets,inspector,compat in batches():
        folder=root/name
        if not folder.is_dir() or _is_reparse(folder):
            raise ValueError("EVIDENCE_FOLDER")
        report=decode(read(folder/"report.json",1_000_000))
        evidence=report.get("receipt_evidence")
        if report.get("status")!="ACTION_HISTORY_PILOT_ATTEMPTS_COMPLETE" or not isinstance(evidence,list) or len(evidence)!=len(targets):
            raise ValueError("EVIDENCE_REPORT")
        for target,record in zip(targets,evidence):
            observed=[]
            def receive(t,raw,status):
                st,found,_,_=inspector(raw,*t)
                if compat:
                    extra=compatible(raw,t,status)
                    if extra is not None:
                        st,found,_=extra
                if st not in ("parsed_nonempty","parsed_no_candidate"):
                    obj=decode(raw)
                    token=obj.get("stat")
                    bucket="exact_twse_no_matching_data" if t[0]=="twse" and token=="很抱歉，沒有符合條件的資料!" else "other_unverified"
                    missing_status[bucket]+=1
                if on_action_row is not None and st in ("parsed_nonempty","parsed_no_candidate"):
                    admitted={e[0] for e in found}
                    if admitted:
                        for row in tables(decode(raw),t[1]):
                            e=event(row,t[0],t[1])
                            if e is not None and e[0] in admitted:
                                on_action_row(e[0],row)
                observed.extend(cash_rows(raw,t,found))
            replay_pair(folder,target,record,on_verified=receive,inspector=inspector)
            count+=1
            for identity,value in observed:
                if identity not in cash:
                    raise ValueError("UNEXPECTED_CASH_IDENTITY")
                candidates[identity].add(value)
                new_cash.add(identity)
    if count!=152:
        raise ValueError("RECEIPT_CONSERVATION")
    missing=cash-set(candidates)
    return candidates,{"new_receipt_pairs_verified":count,"cash_identities_in_frozen_union":len(cash),
        "original_cash_economics_identities":len(original),"cash_identities_in_new_receipts":len(new_cash),
        "cash_identities_with_economics_rows":len(candidates),
        "cash_identities_without_economics_rows":len(missing),
        "cross_receipt_cash_economics_disagreement":sum(len(v)>1 for v in candidates.values()),
        "overlap_original_new_cash_identities":len(set(original)&new_cash),
        "unverified_new_receipt_status_counts":dict(missing_status)}

def run(root,calendar,key):
    events,periods=frozen_events(root,calendar)
    candidates,diag=collect_expanded(root,events)
    witnesses=[]
    result=reconcile(candidates,calendar,lambda cb:verify(root/NAME,key,calendar,BASELINE,on_row=cb),
                     on_witnesses=witnesses.extend)
    if result["price_footer"]["rows_sha256"]!=SNAPSHOT_HASH:
        raise ValueError("PINNED_PRICE_DIGEST")
    if len(witnesses)!=sum(c["strict_cash_arithmetic_witness"] for c in result["markets"].values()):
        raise ValueError("WITNESS_CONSERVATION")
    print(json.dumps({"status":"EXPANDED_CASH_ECONOMICS_RECONCILED",**diag,**result,
         "strict_witness_count":len(witnesses),"prior_strict_witness_count":1144,
         "event_identity_sha256":FINAL_HASH,"reference_session_windows":periods,
         "candidate_amounts_not_entitlement":True,"historical_announcement_vintage_verified":False,
         "approved_training_rows":0,"approved_total_return_rows":0,"model_release":"BLOCKED",
         "http_requests":0,"production_neon_writes":0,"line_messages_sent":0},indent=2,allow_nan=False),flush=True)
    out=analyze(root/NAME,root/OUTPUT,key,calendar,BASELINE,SNAPSHOT_HASH,EXPECTED,FACTOR_HASH,
                acc=CashPaths(calendar,sorted(events),witnesses))
    if out["raw_path_rational_digest"]!=EXPECTED_PATH_HASHES:
        raise ValueError("PINNED_RAW_PATH")
    return {**out,"status":"EXPANDED_STRICT_CASH_SCENARIO_COMPLETE","event_identity_sha256":FINAL_HASH,
        "strict_cash_witness_sha256":result["strict_cash_witness_sha256"],
        "strict_witness_count":len(witnesses),"reference_sha256":EXPECTED_HASH,
        "cash_scenario_only":True,"cash_accrual_not_payment_date":True,
        "entry_day_events_excluded":True,"no_observed_event_not_action_free":True,
        "no_dividend_reinvestment":True,"dividend_taxes_not_applied":True,
        "cash_entitlement_verified":False,"historical_announcement_vintage_verified":False,
        "corporate_action_coverage_verified":False,"original_features_unchanged":True,
        "approved_training_rows":0,"approved_total_return_rows":0,"model_release":"BLOCKED"}

if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--root",type=Path,required=True)
    p.add_argument("--calendar-supplement",type=Path,required=True)
    p.add_argument("--vault",type=Path,required=True)
    a=p.parse_args()
    from scripts.twse_archive_key_vault import load_archive_key_hex
    calendar=load_frozen_calendar(a.root,a.calendar_supplement)
    key=load_archive_key_hex(a.vault)
    try:
        print(json.dumps(run(a.root,calendar,key),indent=2,allow_nan=False))
    finally:
        del key
