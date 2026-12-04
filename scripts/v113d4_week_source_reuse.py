"""V113D.4: reuse dated local source receipts before any missing-week retrieval.

Fixed candidate dates only; never reopen a five-year archive or modify a cache.
Price/action/flow candidates do not establish point-in-time availability,
current listing eligibility, or corporate-action completeness.
"""
import argparse
import base64
from collections import defaultdict
from datetime import datetime,timezone,date,timedelta
import hashlib
import json
from pathlib import Path
import shutil
import time
from urllib.parse import urlencode
from urllib.request import build_opener,HTTPSHandler,Request
from scripts import v113d3_tail_frozen_inference as d
from scripts import v51_daily_increment_research as daily
from scripts import v51_daily_queue_advance as queue
from scripts import v51_institutional_gap_retrieve as inst
from scripts import v51_next_lagged_chip as lag
from scripts import v51_next_session_technical as tech
from scripts import v51_institutional_gap_resume as tls

require=d.require
PARENT_SHA="ce40d1fa13c580c4ed5be0fae0a190172ded96cc94b359200ad5e48e6ff5efd2"
DATES=("2026-11-30","2026-12-01","2026-12-02","2026-12-03","2026-12-04")
MAX=4*1024*1024
INTERVAL=20
TW=timezone(timedelta(hours=8))

def jobs():
    out={}
    for day in DATES:
        for m,k,url,params in daily.quote_jobs(signal=day):
            out[day,m,k]=(url,params)
        for m,params in queue.queries(day).items():
            out[day,m,"institutional"]=(inst.URLS[m],params)
    require(len(out)==45,"PLAN_COUNT")
    return out

def signature(url,params):
    return d.v.a.digest([url,params])

def inspect(key,raw):
    day,m,k=key
    require(isinstance(raw,bytes) and 0<len(raw)<=MAX,"BODY_SIZE")
    if k=="institutional":
        c=inst.inspect(raw,m,day)
        require(c["ARITHMETIC_MATCH"]>=500,"INSTITUTIONAL_COVERAGE")
        return {"status":"ARITHMETIC_CANDIDATE","rows":c["ARITHMETIC_MATCH"]}
    if k in ("quote","regular","full"):
        z=daily.parse_price(m,k,raw,signal=day)
        require(len(z)>=500,"PRICE_COVERAGE")
        return {"status":"PARSED_DATED_QUOTE","rows":len(z)}
    found,status=tech.parse_actions(m,k,raw,expected_day=date.fromisoformat(day))
    require(status in ("PARSED_OBSERVED_EVENTS","EXACT_NO_MATCH_NOT_COVERAGE"),"ACTION_SOURCE_STATUS")
    return {"status":status,"observed_affected_stocks":len(found)}

def read_bytes(path,limit):
    require(path.is_file() and not d.v.p._is_reparse(path),"SOURCE_FILE_SCOPE")
    return tech.read_bounded(path,limit)

def receipt_body(path,key,rec):
    require(set(rec)=={"source","params","raw_sha256","size","captured_at_utc"},"RECEIPT_SCHEMA")
    require(rec["source"]==jobs()[key][0] and rec["params"]==jobs()[key][1],"RECEIPT_REQUEST")
    ts=datetime.fromisoformat(rec["captured_at_utc"])
    require(ts.utcoffset() is not None and ts.astimezone(TW).date()>=date.fromisoformat(key[0]),"RECEIPT_DATE")
    raw=read_bytes(path.with_name(path.name.replace(".receipt.json",".response.json")),MAX)
    require(len(raw)==rec["size"] and hashlib.sha256(raw).hexdigest()==rec["raw_sha256"],"RECEIPT_HASH")
    return raw

def inventory(root,*,inspector=inspect,include_bootstrap=True):
    plan=jobs()
    reverse={signature(*v):k for k,v in plan.items()}
    require(len(reverse)==len(plan),"PLAN_SIGNATURE")
    accepted=defaultdict(dict);bad=defaultdict(int);scanned=0;unreadable=0
    def save(key,raw,rec):
        result=inspector(key,raw)
        sha=hashlib.sha256(raw).hexdigest()
        accepted[key][sha]=(raw,rec,result)
    folders=sorted(root.iterdir())
    require(len(folders)<=10000,"ROOT_ENTRY_CAP")
    for folder in folders:
        if not folder.name.startswith(("v51-","v113d4-")) or not folder.is_dir() or d.v.p._is_reparse(folder):
            continue
        if (folder/".git").exists():continue
        for path in sorted(folder.glob("*.receipt.json")):
            scanned+=1;require(scanned<=30000,"RECEIPT_CAP")
            try:rec=json.loads(read_bytes(path,65536).decode("utf-8-sig"))
            except (ValueError,TypeError,OSError):
                unreadable+=1;continue
            if not isinstance(rec,dict):continue
            key=reverse.get(signature(rec.get("source"),rec.get("params")))
            if key is None:continue
            try:save(key,receipt_body(path,key,rec),rec)
            except (ValueError,TypeError,KeyError,ArithmeticError,OSError):bad[key]+=1
    if include_bootstrap:
        # The existing Nov 30 authenticated-source envelopes have separately pinned body hashes.
        folder=root/"v51-institutional-incremental"
        if folder.is_dir() and not d.v.p._is_reparse(folder):
            template=inst.tpex_template(root)
            for m in ("twse","tpex"):
                key=(DATES[0],m,"institutional")
                path=folder/(m+"-"+DATES[0]+".json.gz")
                if not path.exists():continue
                try:
                    _,_,obj=inst.read(path,root)
                    lag.envelope(m,obj,template)
                    raw=base64.b64decode(obj["raw_base64"],validate=True)
                    require(hashlib.sha256(raw).hexdigest()==daily.BODY_PINS[m],"BOOTSTRAP_BODY_PIN")
                    url,params=plan[key]
                    require(lag.query(m,template)==params,"BOOTSTRAP_QUERY")
                    rec={"source":url,"params":params,"raw_sha256":daily.BODY_PINS[m],
                         "size":len(raw),"captured_at_utc":obj["captured_at_utc"]}
                    save(key,raw,rec)
                except (ValueError,TypeError,KeyError,ArithmeticError,OSError):bad[key]+=1
    return accepted,bad,scanned,unreadable

def fetch(url,params):
    full=url+"?"+urlencode(params)
    opener=build_opener(HTTPSHandler(context=tls.tls_context()),tls.NoRedirect())
    req=Request(full,headers={"Accept":"application/json","User-Agent":"TwStockResearch/1.0"})
    with opener.open(req,timeout=35) as response:
        require(response.status==200 and response.geturl()==full,"HTTP_ENDPOINT_OR_STATUS")
        raw=response.read(MAX+1)
    require(0<len(raw)<=MAX,"RESPONSE_LIMIT")
    return raw

def capture(dest,key,raw,rec,result):
    stem="-".join(key)
    require(hashlib.sha256(raw).hexdigest()==rec["raw_sha256"] and len(raw)==rec["size"],"CAPTURE_HASH")
    d.e.t.write_once(dest/(stem+".response.json"),raw)
    d.e.t.write_once(dest/(stem+".receipt.json"),d.e.t.json_bytes(rec))
    return {"date":key[0],"market":key[1],"kind":key[2],**rec,**result}

def reconcile(dest,accepted,bad,*,retrieve=False,fetcher=fetch,inspector=inspect,
              pause=time.sleep,clock=lambda:datetime.now(timezone.utc)):
    plan=jobs();dest.mkdir(exist_ok=False)
    entries=[];attempts=0;reused=0;stopped=False
    review=any(bad[k] or len(accepted[k])>1 for k in plan)
    for key,(url,params) in plan.items():
        base={"date":key[0],"market":key[1],"kind":key[2]}
        if bad[key] or len(accepted[key])>1:
            entries.append({**base,"status":"SOURCE_REVIEW","candidate_hashes":sorted(accepted[key]),"invalid_receipts":bad[key]})
            continue
        if len(accepted[key])==1:
            raw,rec,result=next(iter(accepted[key].values()))
            entries.append({**capture(dest,key,raw,rec,result),"reused_local_receipt":True})
            reused+=1
        elif retrieve and not review and not stopped:
            if attempts:pause(INTERVAL)
            attempts+=1
            try:
                raw=fetcher(url,params)
                require(isinstance(raw,bytes) and 0<len(raw)<=MAX,"RESPONSE_LIMIT")
                stamp=clock()
                require(stamp.utcoffset()==timedelta(0) and stamp.astimezone(TW).date()>date.fromisoformat(key[0]),"CAPTURE_TIME")
                rec={"source":url,"params":params,"raw_sha256":hashlib.sha256(raw).hexdigest(),
                     "size":len(raw),"captured_at_utc":stamp.isoformat()}
                # Preserve invalid HTTP bodies for diagnosis as well as valid receipts.
                row=capture(dest,key,raw,rec,{})
                entries.append({**row,**inspector(key,raw),"reused_local_receipt":False})
            except (ValueError,TypeError,KeyError,ArithmeticError,OSError) as exc:
                stopped=True
                entries.append({**base,"status":"SOURCE_REVIEW","error_type":type(exc).__name__,"error_code":tech.error_code(exc)})
        else:
            entries.append({**base,"status":"MISSING_OR_NOT_REQUESTED"})
        print("V113D4",*key,entries[-1]["status"],flush=True)
    good={"ARITHMETIC_CANDIDATE","PARSED_DATED_QUOTE","PARSED_OBSERVED_EVENTS","EXACT_NO_MATCH_NOT_COVERAGE"}
    verified=sum(r["status"] in good for r in entries)
    return {"status":"V113D4_WEEK_SOURCE_CANDIDATES_COMPLETE" if verified==45 else "V113D4_WEEK_SOURCE_REVIEW",
        "parent_sha256":PARENT_SHA,"candidate_dates":list(DATES),"planned_source_jobs":45,
        "verified_source_candidates":verified,"reused_local_receipts":reused,"http_request_attempts":attempts,
        "request_interval_seconds":INTERVAL,"automatic_retries":0,"retrieve_missing_requested":retrieve,
        "independent_trading_calendar_verified":False,"corporate_action_coverage_verified":False,
        "historical_publication_time_verified":False,"eligible_roster_verified":False,
        "feature_recomputation_executed":False,"model_fit_runs":0,"actual_predictions_issued":0,
        "approved_training_rows":0,"approved_total_return_rows":0,"production_neon_writes":0,
        "line_messages_sent":0,"orders_submitted":0,"trade_authorized":False,"model_release":"BLOCKED",
        "entries":entries}

def run(root,parent,dest,retrieve):
    r=d.v.c.b.a.pinned(parent,PARENT_SHA,16*1024*1024)
    require(r["status"]=="V113D3_TAIL_HISTORICAL_INFERENCE_COMPLETE"
        and r["feature_report_sha256"]==d.FEATURE_SHA and r["frozen_artifact_sha256"]==d.v.ARTIFACT_SHA
        and r["scored_feature_rows"]==7300 and r["score_rows"]==14600
        and r["latest_historical_signal_date"]=="2026-11-27"
        and r["historical_replay_only"] is True and r["model_release"]=="BLOCKED"
        and r["trade_authorized"] is False and r["actual_predictions_issued"]==0,"PARENT_GATE")
    require(shutil.disk_usage(root).free>1024**3,"FREE_SPACE")
    accepted,bad,scanned,unreadable=inventory(root)
    result=reconcile(dest,accepted,bad,retrieve=retrieve)
    result.update(local_receipts_examined=scanned,unreadable_receipts_skipped=unreadable)
    d.e.t.write_once(dest/"report.json",d.e.t.json_bytes(result))
    return result

def main():
    p=argparse.ArgumentParser(description=__doc__)
    for n in ("root","parent","output"):p.add_argument("--"+n,type=Path,required=True)
    p.add_argument("--retrieve-missing",action="store_true")
    x=p.parse_args();root=x.root.absolute();parent=x.parent.absolute();dest=x.output.absolute()
    require(parent.parent==dest.parent==root and not any(d.v.p._is_reparse(q) or not q.is_dir()
        or (q/".git").exists() for q in (root,*root.parents))
        and not d.v.p._is_reparse(parent) and dest.name.startswith("v113d4-week-sources-")
        and not dest.exists() and not dest.is_symlink(),"PRIVATE_SCOPE")
    result=run(root,parent,dest,x.retrieve_missing)
    print(json.dumps(result,indent=2,allow_nan=False))
    print(dest/"report.json")

if __name__=="__main__":main()
