"""V113H daily intake: offline replay or explicitly requested one-day capture.

Dec 7 is a candidate date, not an independently verified trading session.
No future requests, retries, inference, trading or production writes.
Same-day capture after 20:00 Taipei is a conservative operational gate,
not evidence that every official source was final or available earlier.
"""
import argparse
from datetime import date,datetime,time as daytime,timezone
import hashlib
import json
from pathlib import Path
import shutil
import time
from scripts import v113g1_historical_ledger_preflight as g1

a=g1.a;w=a.w;v=a.v;require=a.require
PARENT_SHA="8b7688b0f79628d4b9a9e5940b3fb2835a6f54ad6e0829c84acffbafc5c011ea"
DAY="2026-12-07"
FIELDS={"source","params","raw_sha256","size","captured_at_utc"}

def plan(day):
    require(day in (a.DATES[-1],DAY),"INTAKE_DATE_SCOPE")
    jobs={(day,m,k):(url,params) for m,k,url,params in w.daily.quote_jobs(signal=day)}
    jobs.update({(day,m,"institutional"):(w.inst.URLS[m],params)
                 for m,params in w.queue.queries(day).items()})
    require(len(jobs)==9,"INTAKE_JOB_COUNT")
    return jobs

def gate(day,now):
    require(day==DAY and isinstance(now,datetime) and now.utcoffset() is not None,
            "CAPTURE_SCOPE")
    t=now.astimezone(w.TW)
    require(t.date()>date.fromisoformat(day) or
            (t.date()==date.fromisoformat(day) and t.time()>=daytime(20)),
            "CAPTURE_NOT_YET_ALLOWED")
    return t

def read_receipt(folder,key,rec):
    require(set(rec)==FIELDS and (rec["source"],rec["params"])==plan(key[0])[key],
            "DAILY_RECEIPT_REQUEST")
    stamp=datetime.fromisoformat(rec["captured_at_utc"])
    require(stamp.utcoffset() is not None and stamp.astimezone(w.TW).date()>=date.fromisoformat(key[0]),
            "DAILY_RECEIPT_DATE")
    if key[0]==DAY:gate(DAY,stamp)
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
            entries.append({**saved,**inspector(key,raw)})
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
    return {"status":"V113H_DAILY_SOURCE_CANDIDATES_COMPLETE" if parsed else "V113H_SOURCE_REVIEW",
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

def offline(folder):
    reference=a.load_week(folder)
    r=v.c.b.a.pinned(folder/"report.json",a.WEEK_SHA,4*1024*1024)
    day=a.DATES[-1]
    entries=[z for z in r["entries"] if z["date"]==day]
    require(decode(day,folder,entries)==reference[day],"DAILY_HISTORICAL_PARITY")
    return report(day,entries,0,"OFFLINE_PINNED_REPLAY",True)

def main():
    p=argparse.ArgumentParser(description=__doc__)
    for n in ("root","parent","sources","output"):p.add_argument("--"+n,type=Path,required=True)
    p.add_argument("--capture-next-candidate",action="store_true")
    x=p.parse_args();root=x.root.absolute();parent=x.parent.absolute()
    folder=x.sources.absolute();out=x.output.absolute()
    require(parent.parent==folder.parent==out.parent==root
        and not any(v.p._is_reparse(q) or not q.is_dir() or (q/".git").exists()
            for q in (root,*root.parents,folder))
        and not v.p._is_reparse(parent) and not out.exists() and not out.is_symlink(),"PRIVATE_SCOPE")
    parent_report=v.c.b.a.pinned(parent,PARENT_SHA,16*1024*1024)
    require(parent_report["status"]=="V113G1_HISTORICAL_LEDGER_PREFLIGHT_COMPLETE"
        and parent_report["selected_paths"]==2856 and parent_report["settled_paths"]==0
        and parent_report["windows_sha256"]==g1.g.digest(parent_report["windows"])
        and parent_report["model_release"]=="BLOCKED","PARENT_SCOPE")
    baseline=offline(folder)
    if x.capture_next_candidate:
        require(out.name.startswith("v113h-daily-sources-") and out.suffix!=".json"
            and shutil.disk_usage(root).free>1024**3,"CAPTURE_DESTINATION")
        entries,attempts=capture(out,DAY)
        complete=all(z["status"] in a.r.GOOD for z in entries)
        if complete:decode(DAY,out,entries)
        result=report(DAY,entries,attempts,"EXPLICIT_DATED_CAPTURE",complete)
        target=out/"report.json"
    else:
        require(out.suffix==".json","REPLAY_DESTINATION")
        result=baseline;target=out
    raw=a.e.t.json_bytes(result);a.e.t.write_once(target,raw)
    print(json.dumps({**result,"report_sha256":hashlib.sha256(raw).hexdigest()},indent=2,allow_nan=False))
    print(target)

if __name__=="__main__":main()
