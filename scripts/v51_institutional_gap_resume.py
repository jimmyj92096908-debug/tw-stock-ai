"""Resume only TWSE gap requests with system TLS trust; replay isolated repairs."""
import argparse
from collections import Counter
from datetime import datetime,timezone
import hashlib
import json
from pathlib import Path
import ssl
import time
from urllib.error import HTTPError,URLError
from urllib.parse import urlencode
from urllib.request import build_opener,HTTPSHandler,HTTPRedirectHandler,Request
from scripts.v51_institutional_gap_retrieve import DATES,OUTPUT,URLS,MAX_BYTES,parameters,inspect,tpex_template
from scripts.v51_institutional_gap_priority import PINS,date_sets
from scripts.v51_institutional_cache_replay import read,run as replay
from scripts.v51_institutional_daily_windows import Windows
from scripts.v51_issuer_depth import load_frozen_calendar
from scripts.v51_archive_reconcile import _is_reparse

RESUME="v51-institutional-gap-pilot-01-twse-system-tls"
TP_COUNTS=(678,695,743,738,751,748,747,749,742,722,729,741,729,720,745,753,747,750,786,790,827,804,811,787)

class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self,*args,**kwargs):
        return None

def tls_context():
    ctx=ssl.create_default_context()
    if ctx.verify_mode!=ssl.CERT_REQUIRED or not ctx.check_hostname:
        raise ValueError("TLS_VERIFICATION_REQUIRED")
    return ctx

def fetch(params):
    url=URLS["twse"]+"?"+urlencode(params)
    opener=build_opener(HTTPSHandler(context=tls_context()),NoRedirect())
    req=Request(url,headers={"Accept":"application/json","User-Agent":"TwStockResearch/1.0"})
    with opener.open(req,timeout=35) as r:
        if r.status!=200 or r.geturl()!=url:
            raise ValueError("HTTP_ENDPOINT_OR_STATUS")
        raw=r.read(MAX_BYTES+1)
    if not 0<len(raw)<=MAX_BYTES:
        raise ValueError("RESPONSE_LIMIT")
    return raw

def error(e):
    r=getattr(e,"reason",None) if isinstance(e,URLError) else e
    out={"error_type":type(e).__name__,"reason_type":type(r).__name__}
    if isinstance(e,HTTPError):
        out["http_status"]=e.code
    if isinstance(r,ssl.SSLCertVerificationError):
        code=getattr(r,"verify_code",None)
        out["certificate_verify_code"]=code if type(code) is int else None
    if isinstance(r,ssl.SSLError):
        reason=getattr(r,"reason",None)
        out["ssl_reason"]=reason if isinstance(reason,str) and len(reason)<=120 and all(c in "ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789_" for c in reason) else None
    if isinstance(e,ValueError) and str(e).isupper() and len(str(e))<80:
        out["error_code"]=str(e)
    return out

def checked_folder(root,name):
    p=root/name
    if not p.is_dir() or _is_reparse(p) or not p.resolve().is_relative_to(root.resolve()):
        raise ValueError("REPAIR_FOLDER")
    return p

def load_pairs(root,folder,m,entries,template):
    out={}
    counts={}
    for e in entries:
        if e.get("market")!=m or e.get("status")!="arithmetic_match":
            continue
        d=e.get("date")
        if d not in DATES or d in out:
            raise ValueError("REPAIR_IDENTITY")
        stem=m+"-"+d
        _,_,receipt=read(folder/(stem+".receipt.json"),root)
        sha,raw,obj=read(folder/(stem+".response.json"),root)
        expected={"market":m,"date":d,"source":URLS[m],"params":parameters(m,d,template),
                  "research_only":True,"response_sha256":sha}
        if any(receipt.get(k)!=v or e.get(k)!=v for k,v in expected.items()):
            raise ValueError("REPAIR_RECEIPT_BINDING")
        if receipt!={k:v for k,v in e.items() if k not in ("status","counts")}:
            raise ValueError("REPAIR_REPORT_BINDING")
        stamp=datetime.fromisoformat(receipt["captured_at_utc"])
        if stamp.utcoffset() is None or stamp.utcoffset().total_seconds()!=0:
            raise ValueError("REPAIR_CAPTURE_TIME")
        c=inspect(raw,m,d)
        if c!=e.get("counts"):
            raise ValueError("REPAIR_COUNTS")
        if c["ARITHMETIC_MATCH"]<500:
            raise ValueError("REPAIR_IMPLAUSIBLY_SMALL")
        out[d]=obj
        counts[d]=c["ARITHMETIC_MATCH"]
    return out,counts

def prior(root):
    folder=checked_folder(root,OUTPUT)
    _,_,report=read(folder/"report.json",root)
    if (report.get("status")!="INSTITUTIONAL_GAP_PILOT_PARTIAL" or report.get("http_request_attempts")!=25
        or report.get("outcomes")!={"blocked":1,"arithmetic_match":24}
        or report.get("admitted_dates_by_market")!={"twse":[],"tpex":list(DATES)}
        or report.get("admitted_arithmetic_rows_by_market")!={"twse":0,"tpex":18032}):
        raise ValueError("PRIOR_REPORT_DRIFT")
    t=tpex_template(root)
    data,counts=load_pairs(root,folder,"tpex",report["entries"],t)
    if tuple(counts.get(d) for d in DATES)!=TP_COUNTS or sum(counts.values())!=18032:
        raise ValueError("TP_EXACT_REPAIR_DRIFT")
    return data

def retrieve(root,*,fetcher=fetch,pause=time.sleep,dates=DATES,output=RESUME,interval=4):
    isolated=(output,tuple(dates),interval)==(RESUME+'-03',DATES[4:],20)
    if not isolated and (output,tuple(dates),interval) not in ((RESUME,DATES,4),(RESUME+'-02',DATES[3:],12)):
        raise ValueError('RETRIEVAL_SCOPE')
    dest=root/output
    dest.mkdir(exist_ok=False)
    entries=[]
    transient_failures=0
    for i,d in enumerate(dates):
        if i:
            pause(interval)
        p=parameters("twse",d,None)
        rec={"market":"twse","date":d,"source":URLS["twse"],"params":p,
             "captured_at_utc":datetime.now(timezone.utc).isoformat(),"research_only":True}
        stem="twse-"+d
        try:
            raw=fetcher(p)
            if not isinstance(raw,bytes) or not 0<len(raw)<=MAX_BYTES:
                raise ValueError("RESPONSE_LIMIT")
            rec["response_sha256"]=hashlib.sha256(raw).hexdigest()
            with (dest/(stem+".response.json")).open("xb") as f:
                f.write(raw)
            with (dest/(stem+".receipt.json")).open("x",encoding="utf-8") as f:
                json.dump(rec,f,ensure_ascii=True)
            sha,raw2,_=read(dest/(stem+".response.json"),root)
            _,_,receipt=read(dest/(stem+".receipt.json"),root)
            if sha!=rec["response_sha256"] or receipt!=rec:
                raise ValueError("READBACK")
            c=inspect(raw2,"twse",d)
            if c["ARITHMETIC_MATCH"]<500:
                raise ValueError("REPAIR_IMPLAUSIBLY_SMALL")
            entries.append({**rec,"status":"arithmetic_match","counts":c})
            print(f"TWSE RESUME {i+1}/{len(dates)} {d} rows={c['ARITHMETIC_MATCH']}",flush=True)
        except (OSError,ValueError,TypeError,KeyError,ArithmeticError) as e:
            diagnostic=error(e)
            entries.append({**rec,"status":"blocked",**diagnostic})
            print(json.dumps({"date":d,**diagnostic}),flush=True)
            # Only a single isolated transport failure may be skipped.
            # Never continue on TLS verification, HTTP status, or data errors.
            if isolated and diagnostic["reason_type"] in ("TimeoutError","ConnectionResetError") and "response_sha256" not in rec:
                transient_failures+=1
                if transient_failures<2:
                    continue
            break
    report={"http_request_attempts":len(entries),"entries":entries,"tls_verification_required":True,
            "tpex_http_requests":0,"research_only":True}
    with (dest/"report.json").open("x",encoding="utf-8") as f:
        json.dump(report,f,indent=2,ensure_ascii=True,allow_nan=False)
    return report

def merge(root,calendar,extra,*,replayer=replay,on_window=None):
    available=date_sets(root,calendar)
    if any(set(v)&available or not set(v)<=set(DATES) or not set(v)<=set(calendar) for v in extra.values()):
        raise ValueError("REPAIR_DATE_OVERLAP")
    old=Windows(calendar)
    new=Windows(calendar,on_window=on_window)
    pending={m:iter(sorted(extra[m])) for m in PINS}
    nxt={m:next(pending[m],None) for m in PINS}
    def flush(m,limit):
        while nxt[m] is not None and (limit is None or nxt[m]<limit):
            d=nxt[m]
            new.consume(m,d,extra[m][d])
            nxt[m]=next(pending[m],None)
    def receive(m,d,obj):
        if d not in available or d==nxt[m]:
            raise ValueError("BASE_DATE")
        old.consume(m,d,obj)
        flush(m,d)
        new.consume(m,d,obj)
    replayer(root,calendar,on_bound=receive)
    for m in PINS:
        flush(m,None)
    b=old.report()
    a=new.report()
    result={}
    for m,p in PINS.items():
        r=b[m]
        if (r["counts"]["ARITHMETIC_MATCH"],r["counts"]["strict20_window_rows"],r["arithmetic_rows_sha256"],r["strict20_windows_sha256"])!=p or old.days[m]!=available:
            raise ValueError("BASELINE_DRIFT")
        if new.days[m]!=available|set(extra[m]):
            raise ValueError("DATE_CONSERVATION")
        result[m]={"verified_repair_dates":len(extra[m]),"arithmetic_dates":len(new.days[m]),
                   "arithmetic_rows":a[m]["counts"]["ARITHMETIC_MATCH"],
                   "strict20_window_rows":a[m]["counts"]["strict20_window_rows"],
                   "strict20_window_dates":len(new.window_days[m]),
                   "additional_window_rows":a[m]["counts"]["strict20_window_rows"]-p[1],
                   "additional_window_dates":len(new.window_days[m])-len(old.window_days[m]),
                   "arithmetic_rows_sha256":a[m]["arithmetic_rows_sha256"],
                   "strict20_windows_sha256":a[m]["strict20_windows_sha256"]}
    return {"status":"INSTITUTIONAL_GAP_ISOLATED_REPLAY_COMPLETE","markets":result,
            "common_strict20_dates":len(new.window_days["twse"]&new.window_days["tpex"]),
            "either_market_strict20_dates":len(new.window_days["twse"]|new.window_days["tpex"]),
            "missing_both_market_coverage_dates":len(set(calendar)-(new.days["twse"]&new.days["tpex"])),
            "original_cache_not_written":True,"historical_publication_time_verified":False,
            "approved_training_rows":0,"model_fit_runs":0,"production_neon_writes":0,
            "line_messages_sent":0,"model_release":"BLOCKED"}

def run(root,calendar,*,resume=False):
    tp=prior(root)
    # Verify the original roster before any request; full hash replay below.
    date_sets(root,calendar)
    report=None
    if resume:
        report=retrieve(root)
    elif (root/RESUME).exists():
        _,_,report=read(checked_folder(root,RESUME)/"report.json",root)
    tw={}
    if report is not None:
        tw,_=load_pairs(root,checked_folder(root,RESUME),"twse",report["entries"],None)
    out=merge(root,calendar,{"twse":tw,"tpex":tp})
    out["http_request_attempts"]=report["http_request_attempts"] if resume else 0
    out["twse_resume_blocker"]=next(({k:v for k,v in e.items() if k in ("date","error_type","reason_type","certificate_verify_code","ssl_reason","http_status","error_code")} for e in report["entries"] if e["status"]=="blocked"),None) if report else None
    return out

if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--root",type=Path,required=True)
    p.add_argument("--calendar-supplement",type=Path,required=True)
    p.add_argument("--resume-twse",action="store_true")
    a=p.parse_args()
    print(json.dumps(run(a.root,load_frozen_calendar(a.root,a.calendar_supplement),resume=a.resume_twse),indent=2,allow_nan=False))
