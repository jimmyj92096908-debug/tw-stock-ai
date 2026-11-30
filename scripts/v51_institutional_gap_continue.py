"""Revalidate first partial batch and continue only its remaining 21 TWSE dates."""
import argparse
import json
from pathlib import Path
from scripts.v51_institutional_gap_resume import (
    RESUME,DATES,prior,checked_folder,load_pairs,merge,retrieve,read)
from scripts.v51_issuer_depth import load_frozen_calendar

OUTPUT=RESUME+"-02"
FIRST_COUNTS=(956,966,1000)
PINS={
 "twse":(3,935584,474010,504,"2229811ec84dccd81cadaf5dbd7359077dae98ba44e15f4f246c8d536f5ea3c5","6f2e23096b757d36d4cb0f27ec63ee86828dee49ed55d1f62643d2010a34d4ad"),
 "tpex":(24,688650,467087,810,"903636791d1d131824ec26f9c984fcd01008a3d29dc7378311c2f2016bf71fac","7df6a4792432f9d8c99e38dc6f913091f34e2670b571789c801b7504fd13ca97")}

def validate_report(report,dates):
    entries=report["entries"]
    if not isinstance(entries,list) or not 1<=len(entries)<=len(dates) or report.get("http_request_attempts")!=len(entries) or report.get("tpex_http_requests")!=0 or report.get("tls_verification_required") is not True or report.get("research_only") is not True:
        raise ValueError("REPORT_SCOPE")
    if any(e.get("market")!="twse" or e.get("date")!=d for e,d in zip(entries,dates)):
        raise ValueError("REPORT_ORDER")
    statuses=[e.get("status") for e in entries]
    if statuses!=["arithmetic_match"]*len(entries) and statuses!=["arithmetic_match"]*(len(entries)-1)+["blocked"]:
        raise ValueError("REPORT_STATUS")
    if statuses[-1]=="arithmetic_match" and len(entries)!=len(dates):
        raise ValueError("REPORT_INCOMPLETE")
    return entries

def first(root):
    f=checked_folder(root,RESUME)
    _,_,r=read(f/"report.json",root)
    e=validate_report(r,DATES)
    if len(e)!=4 or e[-1].get("status")!="blocked" or e[-1].get("reason_type")!="ConnectionResetError":
        raise ValueError("FIRST_REPORT_DRIFT")
    rows,counts=load_pairs(root,f,"twse",e,None)
    if set(rows)!=set(DATES[:3]) or tuple(counts[d] for d in DATES[:3])!=FIRST_COUNTS:
        raise ValueError("FIRST_REPAIR_DRIFT")
    return rows

def check_baseline(r):
    for m,p in PINS.items():
        a=r["markets"][m]
        if tuple(a[k] for k in ("verified_repair_dates","arithmetic_rows","strict20_window_rows","strict20_window_dates","arithmetic_rows_sha256","strict20_windows_sha256"))!=p:
            raise ValueError("PINNED_EXPANDED_DRIFT")

def run(root,calendar,*,resume=False,retriever=retrieve):
    tp=prior(root)
    tw=first(root)
    baseline=merge(root,calendar,{"twse":tw,"tpex":tp})
    check_baseline(baseline)
    report=None
    if resume:
        report=retriever(root,dates=DATES[3:],output=OUTPUT,interval=12)
    elif (root/OUTPUT).exists():
        _,_,report=read(checked_folder(root,OUTPUT)/"report.json",root)
    if report is not None:
        entries=validate_report(report,DATES[3:])
        extra,_=load_pairs(root,checked_folder(root,OUTPUT),"twse",entries,None)
        if set(extra)&set(tw) or not set(extra)<=set(DATES[3:]):
            raise ValueError("REPAIR_OVERLAP")
        tw.update(extra)
        result=merge(root,calendar,{"twse":tw,"tpex":tp})
    else:
        result=baseline
    result["status"]="INSTITUTIONAL_GAP_CONTINUATION_REPLAY_COMPLETE"
    result["new_twse_repair_dates"]=len(tw)-3
    result["remaining_first_batch_twse_dates"]=sorted(set(DATES)-set(tw))
    result["http_request_attempts"]=report["http_request_attempts"] if resume else 0
    result["tpex_http_requests"]=0
    result["prior_repair_pins_verified"]=True
    result["first_batch_both_markets_complete"]=len(tw)==24
    result["blocker"]=next(({k:v for k,v in e.items() if k in ("date","error_type","reason_type","certificate_verify_code","ssl_reason","http_status","error_code")} for e in report["entries"] if e["status"]=="blocked"),None) if report else None
    return result

if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--root",type=Path,required=True)
    p.add_argument("--calendar-supplement",type=Path,required=True)
    p.add_argument("--continue-twse",action="store_true")
    a=p.parse_args()
    print(json.dumps(run(a.root,load_frozen_calendar(a.root,a.calendar_supplement),resume=a.continue_twse),indent=2,allow_nan=False))
