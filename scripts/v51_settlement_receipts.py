"""Offline settlement from authenticated daily bundles and original source receipts.

Only the first Dec 1 research signal is supported. Calendar remains owner
supplied, not independently exchange-certified. No HTTP or live settlement.
"""
import argparse
from datetime import date,datetime,timezone
import hashlib
import json
from pathlib import Path
from scripts.v51_daily_increment_research import (
    SIGNAL,LAG,SEED_PIN,STATE_PIN,TW,time_gate,quote_jobs,parse_price,
    parse_actions,signal_bar,load_frozen_calendar,read_bounded,secret_from_key,LIMIT)
from scripts.v51_daily_bundle import read_marker,file_meta
from scripts.v51_next_lagged_chip import open_state,MAX_STATE
from scripts.v51_next_session_technical import replay_saved
from scripts.v51_mops_daily_score import MANIFEST,digest,instant
from scripts.v51_research_settlement import settle,selections,HORIZON,iso
from scripts.v51_session_resume import session_calendar

def child(root,name):
    if (not isinstance(name,str) or not name or name in (".","..")
        or "/" in name or "\\" in name or ":" in name or Path(name).name!=name):
        raise ValueError("SETTLEMENT_LOCAL_PATH")
    return root/name

def validate_archive(marker,archive,calendar,parent_seed,parent_chip,parent_marker):
    d=calendar[-1]
    p=marker["technical_proof"]
    if (marker.get("signal_date")!=d or marker.get("calendar_sha256")!=digest(calendar)
        or p.get("signal_date")!=d or p.get("manifest_sha256")!=MANIFEST
        or p.get("research_only") is not True
        or p.get("parent_seed_records_sha256")!=parent_seed
        or p.get("parent_chip_ciphertext_sha256")!=parent_chip
        or p.get("parent_completion_marker_sha256")!=parent_marker):
        raise ValueError("SETTLEMENT_MARKER_CHAIN")
    if (archive.get("archive_type")!="LOCAL_DATED_RESEARCH_SCORES_UNAPPROVED"
        or archive.get("signal_date")!=d or archive.get("chip_reference_date")!=calendar[-2]
        or archive.get("manifest_sha256")!=MANIFEST
        or archive.get("technical_seed_records_sha256")!=parent_seed
        or archive.get("chip_ciphertext_sha256")!=parent_chip
        or archive.get("trade_authorized") is not False
        or archive.get("prospective_holdout_started") is not False
        or digest(archive["scores"])!=p["research_scores_sha256"]
        or digest(archive["feature_rows"])!=p["joined_feature_sha256"]
        or digest(archive["source_receipts"])!=p["source_receipts_sha256"]):
        raise ValueError("SETTLEMENT_ARCHIVE_BINDING")
    stamp=instant(archive["local_archived_utc"])
    if not time_gate(stamp,signal=d):
        raise ValueError("SETTLEMENT_ARCHIVE_TIME")
    cohort,_=selections(archive["scores"])
    if (len(cohort)!=marker["counts"]["joined_rows"]
        or sum(map(len,archive["scores"].values()))!=marker["counts"]["score_rows"]):
        raise ValueError("SETTLEMENT_ARCHIVE_COUNTS")
    return stamp

def replay_day(folder,archive,d,cohort):
    plan=quote_jobs(signal=d)
    receipts=archive["source_receipts"]
    if len(receipts)!=len(plan) or [(r["market"],r["kind"]) for r in receipts]!=[(m,k) for m,k,_,_ in plan]:
        raise ValueError("SETTLEMENT_RECEIPT_ROSTER")
    stamp=instant(archive["local_archived_utc"])
    previous=None
    prices={}
    affected=set()
    for (m,k,url,params),r in zip(plan,receipts):
        t=instant(r["captured_at_utc"])
        if (r["date"]!=d or not time_gate(t,signal=d) or t>stamp
            or (previous is not None and t<previous)):
            raise ValueError("SETTLEMENT_RECEIPT_TIME")
        previous=t
        raw,_=replay_saved(folder,r,url,params)
        if k in ("quote","regular","full"):
            bars=parse_price(m,k,raw,signal=d)
            if r.get("status")!="PARSED_DATED_QUOTE" or len(bars)!=r.get("rows"):
                raise ValueError("SETTLEMENT_QUOTE_PARITY")
            prices[m,k]=bars
        else:
            found,status=parse_actions(m,k,raw,expected_day=date.fromisoformat(d))
            if r.get("status")!=status or len(found)!=r.get("observed_affected_stocks"):
                raise ValueError("SETTLEMENT_ACTION_PARITY")
            affected.update(found)
    rows=[]
    for m,s in cohort:
        key=m,s
        if m=="twse":
            bar=prices[m,"quote"].get(key)
        else:
            bar=signal_bar(prices[m,"full"].get(key),prices[m,"regular"].get(key))
        if bar is not None:
            rows.append([m,s,d,bar["open"],bar["close"],bar["volume"]])
    return rows,affected&set(cohort)

def chain_days(base,spec,as_of):
    iso(as_of)
    if (not isinstance(spec,list) or not 1<=len(spec)<=HORIZON+1
        or any(not isinstance(r,dict) or set(r)!={"date","marker","source_folder"} for r in spec)):
        raise ValueError("SETTLEMENT_CHAIN_SPEC")
    days=[iso(r["date"]) for r in spec]
    if days[0]!=SIGNAL or days[-1]>as_of or days!=sorted(set(days)):
        raise ValueError("SETTLEMENT_CHAIN_DATES")
    if len(days)>1:
        session_calendar(base,days,days[-1])
    if (len({r["marker"] for r in spec})!=len(days)
        or len({r["source_folder"] for r in spec})!=len(days)):
        raise ValueError("SETTLEMENT_DUPLICATE_PATH")
    return days

def run(root,secret,base,spec,as_of):
    days=chain_days(base,spec,as_of)
    if base[-1]!=LAG:
        raise ValueError("SETTLEMENT_BASE")
    seed,chip,parent=SEED_PIN,STATE_PIN,None
    scores=None
    cohort=None
    rows=[]
    affected=set()
    reviewed=[]
    mature=len(days)==HORIZON+1
    for i,(d,e) in enumerate(zip(days,spec)):
        path=child(root,e["marker"])
        folder=child(root,e["source_folder"])
        marker=read_marker(root,path,secret)
        meta=file_meta(root,path,MAX_STATE+100)
        raw=read_bounded(root/marker["artifacts"]["archive"]["file"],MAX_STATE+100)
        if hashlib.sha256(raw).hexdigest()!=marker["artifacts"]["archive"]["sha256"]:
            raise ValueError("SETTLEMENT_ARCHIVE_DRIFT")
        archive=open_state(raw,secret)
        validate_archive(marker,archive,base+days[:i+1],seed,chip,parent)
        if i==0:
            scores=archive["scores"]
            cohort,_=selections(scores)
        elif mature:
            new,actions=replay_day(folder,archive,d,cohort)
            rows.extend(new)
            affected.update(actions)
        if file_meta(root,path,MAX_STATE+100)!=meta:
            raise ValueError("SETTLEMENT_MARKER_DRIFT")
        seed=marker["technical_records_sha256"]
        chip=marker["artifacts"]["chip"]["sha256"]
        parent=meta["sha256"]
        reviewed.append(parent)
    result=settle(scores,days,SIGNAL,as_of,rows,sorted(affected))
    result.update(authenticated_bundle_chain=True,authenticated_bundle_days=len(days),
                  owner_calendar_not_independently_verified=True,
                  completion_marker_chain_sha256=digest(reviewed),
                  replayed_price_action_receipts=(len(days)-1)*7 if mature else 0,
                  http_request_attempts=0,local_capture_time_not_independently_attested=True)
    return result

def main():
    p=argparse.ArgumentParser(description=__doc__)
    for n in ("root","calendar-supplement","vault","chain"):
        p.add_argument("--"+n,type=Path,required=True)
    p.add_argument("--as-of",required=True)
    a=p.parse_args()
    if iso(a.as_of)>datetime.now(timezone.utc).astimezone(TW).date().isoformat():
        raise ValueError("SETTLEMENT_FUTURE_AS_OF")
    base=load_frozen_calendar(a.root,a.calendar_supplement)+[LAG]
    spec=json.loads(read_bounded(a.chain,LIMIT))
    from scripts.twse_archive_key_vault import load_archive_key_hex
    key=load_archive_key_hex(a.vault)
    try:
        secret=secret_from_key(key)
    finally:
        del key
    try:
        result=run(a.root,secret,base,spec,a.as_of)
    finally:
        del secret
    print(json.dumps(result,indent=2,allow_nan=False))

if __name__=="__main__":
    main()
