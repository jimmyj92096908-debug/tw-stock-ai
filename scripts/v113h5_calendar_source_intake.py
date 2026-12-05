"""Calendar-scoped daily capture, preserving V113H parsers and receipt format.

Only dates in the accepted December annual schedule; no calendar certification.
No automatic retries, no changes to old reports. Captures are local research.
"""
import hashlib
import json
from datetime import date,datetime,timezone
from pathlib import Path
import time
from scripts import v113h4_calendar_chain as cal
from scripts import v113h_daily_source_intake as h

a=h.a;w=h.w;v=h.v;require=h.require
FIELDS=h.FIELDS
PARENT_SHA=h.PARENT_SHA

def plan(day):
    require(day==cal.ASOF or day in cal.schedule(),"INTAKE_DATE_SCOPE")
    jobs={(day,m,k):(url,params) for m,k,url,params in w.daily.quote_jobs(signal=day)}
    jobs.update({(day,m,"institutional"):(w.inst.URLS[m],params)
                 for m,params in w.queue.queries(day).items()})
    require(len(jobs)==9,"INTAKE_JOB_COUNT")
    return jobs

def gate(day,now):
    days=[cal.ASOF,*cal.schedule()]
    require(day in days[1:],"CAPTURE_SCOPE")
    return cal.gate(days[days.index(day)-1],day,now)

def read_receipt(folder,key,rec):
    require(set(rec)==FIELDS and (rec["source"],rec["params"])==plan(key[0])[key],
            "DAILY_RECEIPT_REQUEST")
    stamp=datetime.fromisoformat(rec["captured_at_utc"])
    require(stamp.utcoffset() is not None and stamp.astimezone(w.TW).date()>=date.fromisoformat(key[0]),
            "DAILY_RECEIPT_DATE")
    if key[0]!=cal.ASOF:gate(key[0],stamp)
    raw=w.read_bytes(folder/("-".join(key)+".response.json"),w.MAX)
    require(type(rec["size"]) is int and len(raw)==rec["size"] and
            hashlib.sha256(raw).hexdigest()==rec["raw_sha256"],"DAILY_RECEIPT_HASH")
    return raw

def decode(day,folder,entries):
    jobs=plan(day)
    require([a.r.key_of(z) for z in entries]==list(jobs),"DAILY_RECEIPT_ROSTER")
    out={"prices":{},"affected":set(),"bodies":{}}
    for row in entries:
        key=a.r.key_of(row);_,m,k=key
        rec=json.loads(w.read_bytes(folder/("-".join(key)+".receipt.json"),65536).decode("utf-8-sig"))
        require(rec=={n:row[n] for n in FIELDS},"DAILY_RECEIPT_BINDING")
        raw=read_receipt(folder,key,rec)
        result=w.inspect(key,raw)
        require(all(row.get(n)==z for n,z in result.items()),"DAILY_PARSE_PARITY")
        if k=="institutional":out["bodies"][m]=w.inst.decode(raw)
        elif k in ("quote","regular","full"):out["prices"][m,k]=w.daily.parse_price(m,k,raw,signal=day)
        else:
            affected,status=w.tech.parse_actions(m,k,raw,expected_day=date.fromisoformat(day))
            require(status==result["status"],"DAILY_ACTION_PARITY")
            out["affected"].update(affected)
    return out

def capture(dest,day,*,fetcher=w.fetch,clock=lambda:datetime.now(timezone.utc),pause=time.sleep,inspector=w.inspect):
    gate(day,clock())
    jobs=plan(day);dest.mkdir(exist_ok=False)
    entries=[];attempts=0;stopped=False
    for key,(url,params) in jobs.items():
        base=dict(zip(("date","market","kind"),key))
        if stopped:
            entries.append({**base,"status":"MISSING_OR_NOT_REQUESTED"})
            continue
        if attempts:pause(w.INTERVAL)
        gate(day,clock())
        attempts+=1
        try:
            raw=fetcher(url,params)
            require(type(raw) is bytes and 0<len(raw)<=w.MAX,"BODY_SIZE")
            stamp=clock();gate(day,stamp)
            rec={"source":url,"params":params,"raw_sha256":hashlib.sha256(raw).hexdigest(),
                 "size":len(raw),"captured_at_utc":stamp.astimezone(timezone.utc).isoformat()}
            saved=w.capture(dest,key,raw,rec,{})
            result=inspector(key,raw)
            require(result["status"] in a.r.GOOD,"SOURCE_STATUS")
            entries.append({**saved,**result})
        except (ValueError,TypeError,KeyError,ArithmeticError,OSError) as exc:
            entries.append({**base,"status":"SOURCE_REVIEW","error_type":type(exc).__name__,
                            "error_code":w.tech.error_code(exc)})
            stopped=True
        print("V113H",*key,entries[-1]["status"],flush=True)
    require(attempts<=9,"REQUEST_BUDGET")
    return entries,attempts

def report(day,entries,attempts,mode,parsed):
    good=sum(z["status"] in a.r.GOOD for z in entries)
    require(len(entries)==9 and (parsed==(good==9)),"INTAKE_CONSERVATION")
    return {"status":"V113H5_DAILY_SOURCE_CANDIDATES_COMPLETE" if parsed else "V113H5_SOURCE_REVIEW",
        "mode":mode,"candidate_date":day,"historical_ledger_sha256":PARENT_SHA,
        "planned_source_jobs":9,"verified_source_candidates":good,"http_request_attempts":attempts,
        "automatic_retries":0,"request_interval_seconds":w.INTERVAL,
        "parsed_source_readback":parsed,"entries":entries,"entries_sha256":v.a.digest(entries),
        "independent_calendar_verified":False,"eligible_roster_verified":False,
        "corporate_action_coverage_verified":False,"historical_availability_verified":False,
        "live_scheduler_enabled":False,"prospective_protocol_activated":False,
        "profitability_verified":False,"real_next_session_advanced":False,
        "actual_predictions_issued":0,"model_fit_runs":0,"production_neon_writes":0,
        "line_messages_sent":0,"orders_submitted":0,"trade_authorized":False,"model_release":"BLOCKED"}


def load(folder,pin,day,now):
    gate(day,now)
    cal.o.safe_dir(folder)
    r=v.c.b.a.pinned(folder/"report.json",pin,1024*1024)
    require(r["status"]=="V113H5_DAILY_SOURCE_CANDIDATES_COMPLETE"
        and r==report(day,r["entries"],9,"EXPLICIT_DATED_CAPTURE",True),"CAPTURE_REPORT_SCOPE")
    require(all(z["status"] in a.r.GOOD for z in r["entries"]),"CAPTURE_SOURCE_STATUS")
    for z in r["entries"]:
        stamp=datetime.fromisoformat(z["captured_at_utc"])
        gate(day,stamp)
        require(stamp<=now,"CAPTURE_FROM_FUTURE")
    result=decode(day,folder,r["entries"])
    require(cal.r.f.file_sha(folder/"report.json")==pin,"CAPTURE_REPORT_CHANGED")
    return result

def stage(work,day,now,*,fetcher=w.fetch,pause=time.sleep,inspector=w.inspect):
    gate(day,now())
    def produce(folder):
        rows,n=capture(folder,day,clock=now,fetcher=fetcher,pause=pause,inspector=inspector)
        complete=all(z["status"] in a.r.GOOD for z in rows)
        if complete:decode(day,folder,rows)
        cal.o.write(folder/"report.json",report(day,rows,n,"EXPLICIT_DATED_CAPTURE",complete))
    def verify(folder):
        pin=cal.r.f.file_sha(folder/"report.json")
        return pin,load(folder,pin,day,now())
    return cal.o.directory_stage(work/"sources",produce,verify)
