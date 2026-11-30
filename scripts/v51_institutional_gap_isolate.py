"""Skip the repeatedly blocked TWSE date; preserve all prior evidence."""
import argparse
import json
from pathlib import Path
from scripts.v51_institutional_gap_continue import first,check_baseline,validate_report,OUTPUT as SECOND
from scripts.v51_institutional_gap_resume import RESUME,DATES,prior,checked_folder,load_pairs,merge,retrieve,read
from scripts.v51_issuer_depth import load_frozen_calendar

OUTPUT=RESUME+"-03"
TARGETS=DATES[4:]
DEFERRED=DATES[3]

def validate_isolated(report):
    es=report["entries"]
    if (not isinstance(es,list) or not 1<=len(es)<=len(TARGETS)
        or report.get("http_request_attempts")!=len(es) or report.get("tpex_http_requests")!=0
        or report.get("tls_verification_required") is not True or report.get("research_only") is not True):
        raise ValueError("REPORT_SCOPE")
    transient=0
    stopped=False
    for i,e in enumerate(es):
        if stopped or e.get("market")!="twse" or e.get("date")!=TARGETS[i]:
            raise ValueError("REPORT_ORDER_OR_STOP")
        if e.get("status")=="arithmetic_match":
            continue
        if e.get("status")!="blocked":
            raise ValueError("REPORT_STATUS")
        if e.get("reason_type") in ("TimeoutError","ConnectionResetError") and "response_sha256" not in e:
            transient+=1
            stopped=transient>=2
        else:
            stopped=True
    if len(es)<len(TARGETS) and not stopped:
        raise ValueError("REPORT_INCOMPLETE")
    return es

def run(root,calendar,*,download=False,retriever=retrieve):
    tp=prior(root)
    tw=first(root)
    f=checked_folder(root,SECOND)
    _,_,r=read(f/"report.json",root)
    es=validate_report(r,DATES[3:])
    if len(es)!=1 or es[0].get("status")!="blocked" or es[0].get("reason_type")!="TimeoutError" or "response_sha256" in es[0]:
        raise ValueError("SECOND_REPORT_DRIFT")
    baseline=merge(root,calendar,{"twse":tw,"tpex":tp})
    check_baseline(baseline)
    report=None
    if download:
        report=retriever(root,dates=TARGETS,output=OUTPUT,interval=20)
    elif (root/OUTPUT).exists():
        _,_,report=read(checked_folder(root,OUTPUT)/"report.json",root)
    entries=[]
    if report is not None:
        entries=validate_isolated(report)
        extra,_=load_pairs(root,checked_folder(root,OUTPUT),"twse",entries,None)
        if set(extra)&set(tw) or not set(extra)<=set(TARGETS):
            raise ValueError("OVERLAP")
        tw.update(extra)
        result=merge(root,calendar,{"twse":tw,"tpex":tp}) if extra else baseline
    else:
        result=baseline
    result.update(status="INSTITUTIONAL_GAP_ISOLATED_CONTINUATION_COMPLETE",
                  deferred_date=DEFERRED,new_twse_repair_dates=len(tw)-3,
                  remaining_first_batch_twse_dates=sorted(set(DATES)-set(tw)),
                  http_request_attempts=len(entries) if download else 0,
                  tpex_http_requests=0,prior_repair_pins_verified=True,
                  blockers=[{k:v for k,v in e.items() if k in ("date","error_type","reason_type","http_status","ssl_reason","certificate_verify_code","error_code")} for e in entries if e["status"]=="blocked"],
                  first_batch_both_markets_complete=len(tw)==24)
    return result

if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--root",type=Path,required=True)
    p.add_argument("--calendar-supplement",type=Path,required=True)
    p.add_argument("--retrieve-isolated",action="store_true")
    a=p.parse_args()
    print(json.dumps(run(a.root,load_frozen_calendar(a.root,a.calendar_supplement),download=a.retrieve_isolated),indent=2,allow_nan=False))
