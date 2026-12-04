"""V107D bounded resumable monthly notice research archive.
Month query coverage is NOT historical completeness or verified availability.
Public raw bytes remain local. No retries, no model admission.
"""
import argparse
from calendar import monthrange
from datetime import date,datetime,timezone,timedelta
import json
from pathlib import Path
import re
import shutil
import time
from scripts import v107_disposition_source_pilot as p
from scripts import v107_disposition_schema_replay as prior
from scripts import v107_disposition_semantic_pilot as semantic

require=p.require
FIRST="2021-11-23"; LAST="2026-11-27"
MAX_REQUESTS=12
MAX_STORE=2*1024**3
STORE="v107d-notice-history"
KNOWN_QUARANTINE_JOB="2024-06-tpex-disposition"
KNOWN_QUARANTINE_SHA="42fe15390876ec14b50e4bfbea6b1f3a4b21f19380796242b1a68fa2bd8343e1"
REVIEWED_PLACEHOLDER_PINS={
    "2024-06-tpex-disposition":KNOWN_QUARANTINE_SHA,
    "2026-11-tpex-disposition":"dc8f5560b8b7fdf914823d394a1e25813c3e0f2b57c0cc743af0d36c15ddc037",
}
TW_ATTENTION_DATES=("公告日期","公布日期","日期")
TW_ATTENTION_ANCHORS={"證券代號","證券名稱","累計次數","注意交易資訊","收盤價","本益比"}

def months():
    return [f"{y:04d}-{m:02d}" for y in range(2021,2027) for m in range(1,13)
            if FIRST[:7]<=f"{y:04d}-{m:02d}"<=LAST[:7]]

def bounds(month):
    require(month in months(),"MONTH_SCOPE")
    y,m=map(int,month.split("-"))
    return max(FIRST,month+"-01"),min(LAST,month+f"-{monthrange(y,m)[1]:02d}")

def job(m,k,month):
    require((m,k) in p.URLS,"JOB_SCOPE")
    a,b=bounds(month)
    def fmt(s):
        d=date.fromisoformat(s)
        return d.strftime("%Y%m%d") if m=="twse" else f"{d.year-1911:03d}/{d.month:02d}/{d.day:02d}"
    return p.URLS[m,k],{"startDate":fmt(a),"endDate":fmt(b),"response":"json"}

def tw_table(raw):
    p.inspect(raw)
    obj=prior.decode(raw)
    ts=[t for t in [obj,*obj.get("tables",[])] if "fields" in t and "data" in t]
    matches=[t for t in ts if "證券代號" in t["fields"] and
             sum(x in t["fields"] for x in TW_ATTENTION_DATES)==1 and
             ("日期" not in t["fields"] or TW_ATTENTION_ANCHORS.issubset(t["fields"]))]
    require(len(matches)==1,"TW_ATTENTION_SCHEMA_REVIEW")
    t=matches[0]
    require(len(set(t["fields"]))==len(t["fields"]),"FIELD_DUPLICATE")
    return t

def tw_attention_date(value):
    # TWSE notice report displays ROC dates with dots, unlike disposal
    # and TPEx. Keep the other source parsers unchanged.
    require(isinstance(value,str) and re.fullmatch(r"[0-9]{3}([./])[0-9]{2}\1[0-9]{2}",value),"TW_ATTENTION_ROC_DATE")
    return prior.roc(value.replace(".","/"))

def tw_attention(raw,a,b,fields):
    t=tw_table(raw)
    require(tuple(t["fields"])==fields,"TW_ATTENTION_FIELD_DRIFT")
    di=next(fields.index(k) for k in TW_ATTENTION_DATES if k in fields)
    si=fields.index("證券代號")
    days={};pairs=set();eligible=0
    for i,row in enumerate(t["data"]):
        try:
            d=tw_attention_date(row[di])
        except ValueError:
            print("TW_ATTENTION_DATE_REVIEW "+json.dumps({"row_index":i,
                "value_type":type(row[di]).__name__,"value":str(row[di])[:100]},ensure_ascii=False),flush=True)
            raise
        require(a<=d<=b,"ATTENTION_DATE_OUTSIDE")
        sid=row[si]
        require(isinstance(sid,str) and bool(re.fullmatch(r"[0-9A-Z]+",sid)),"ATTENTION_CODE")
        days[d]=days.get(d,0)+1;pairs.add((d,sid))
        eligible+=bool(re.fullmatch(r"[1-9][0-9]{3}",sid)) and sid not in ("1589","1808")
    return {"source_rows":len(t["data"]),"distinct_security_dates":len(pairs),
        "duplicate_security_date_rows":len(t["data"])-len(pairs),"four_digit_candidates":eligible,
        "rows_by_announcement_date":days,"observed_dates_in_range":True,
        "query_date_echo_independently_verified":False}

def parse(m,k,month,raw,fields):
    a,b=bounds(month)
    if k=="disposition":
        x=semantic.parse(m,raw,a,b,history=True)
        return {k:v for k,v in x.items() if k not in ("candidates","outside_window_rows")} | {"outside_window_count":len(x["outside_window_rows"])}
    if m=="twse":
        return tw_attention(raw,a,b,fields)
    x=prior.attention_scope(prior.decode(raw),a,b)
    return {"source_rows":x["rows"],**x}

def baseline(folder,recent):
    old=prior.run(folder)
    require(old["verified_raw_receipts"]==7,"BASELINE_RECEIPTS")
    fields=None
    for x in old["results"]:
        if (x["market"],x["kind"])==("twse","attention"):
            raw=p.read_bounded(folder/("twse-attention-"+x["start"]+".raw"),p.MAX)
            require(p.sha(raw)==x["sha256"],"BASELINE_HASH")
            # Print only bounded public schema evidence before validation so
            # a future drift is diagnosable without another source request.
            print("TW_ATTENTION_BASELINE "+json.dumps({"start":x["start"],"end":x["end"],
                "tables":[{"title":t["title"],"fields":t["fields"],"row_count":t["row_count"]}
                          for t in x["profile"]["tables"]]},ensure_ascii=False),flush=True)
            f=tuple(tw_table(raw)["fields"])
            require(fields is None or f==fields,"TW_ATTENTION_PILOT_DRIFT")
            fields=f
            t=tw_table(raw)
            di=next(fields.index(k) for k in TW_ATTENTION_DATES if k in fields)
            print("TW_ATTENTION_DATE_SAMPLE "+json.dumps({
                "start":x["start"],"end":x["end"],
                "samples":[str(row[di])[:100] for row in t["data"][:3]]},ensure_ascii=False),flush=True)
            tw_attention(raw,x["start"],x["end"],fields)
    require(fields is not None,"TW_ATTENTION_FIELDS")
    report=prior.decode(p.read_bounded(recent/"report.json",p.MAX))
    require(report["status"]=="V107C_DISPOSITION_CANDIDATE_PILOT_COMPLETE" and not report["offline_parse_failures"],"V107C_STATUS")
    raw=p.read_bounded(recent/"tpex-disposition-2026-11-23.raw",p.MAX)
    require(p.sha(raw)==report["recent_receipt"]["sha256"]=="3cec5af94033ecadbe2d115530baff554240decbe660421e50310a9396b01524","V107C_RECENT_PIN")
    semantic.parse("tpex",raw,*p.WINDOWS[1])
    return fields

def fetch(m,k,month):
    import requests
    url,params=job(m,k,month)
    with requests.get(url,params=params,headers={"User-Agent":"TaiwanStockResearch/1.0","Accept":"application/json"},
                      timeout=(15,60),allow_redirects=False,stream=True) as r:
        require(r.status_code==200,"HTTP_STATUS_"+str(r.status_code))
        raw=bytearray()
        for chunk in r.iter_content(65536):
            raw.extend(chunk);require(len(raw)<=p.MAX,"BODY_SIZE")
    require(bool(raw),"EMPTY_BODY")
    return bytes(raw)

def usage(store):
    n=0
    for x in store.rglob("*"):
        require(not p._is_reparse(x),"STORE_REPARSE")
        if x.is_file():n+=x.stat().st_size
    return n

def identity(m,k,month):
    u,q=job(m,k,month)
    return {"market":m,"kind":k,"month":month,"url":u,"params":q}

def read_job(path,m,k,month,fields):
    require(path.is_dir() and not p._is_reparse(path),"JOB_FOLDER")
    r=prior.decode(p.read_bounded(path/"receipt.json",p.MAX))
    require(all(r.get(k)==v for k,v in identity(m,k,month).items()),"JOB_IDENTITY")
    require(r["status"]=="PARSED","BLOCKED_OR_INCOMPLETE_JOB")
    raw=p.read_bounded(path/"source.raw",p.MAX)
    require(len(raw)==r["bytes"] and p.sha(raw)==r["sha256"],"RAW_HASH")
    t=datetime.fromisoformat(r["captured_at_utc"])
    require(t.utcoffset()==timedelta(0),"CAPTURE_TIME")
    require(parse(m,k,month,raw,fields)==r["summary"],"PARSE_REPLAY")
    return r

def replay_reviewed_placeholder(path):
    """Recover only exact owner-observed failed receipts using the full
    original raw body. No edit to original receipt, no dropped rows.
    Return a freshly derived in-memory parsed receipt on every run.
    """
    require(path.name in REVIEWED_PLACEHOLDER_PINS and path.is_dir() and not p._is_reparse(path),"REVIEWED_SCOPE")
    month=path.name[:7]
    r=prior.decode(p.read_bounded(path/"receipt.json",p.MAX))
    require(all(r.get(k)==v for k,v in identity("tpex","disposition",month).items()),"JOB_IDENTITY")
    require(r["status"]=="BLOCKED" and r["error_type"]=="ValueError" and r["error_code"]=="PLACEHOLDER_SCHEMA","REVIEWED_RECEIPT")
    raw=p.read_bounded(path/"source.raw",p.MAX)
    require(len(raw)==r["bytes"] and p.sha(raw)==r["sha256"]==REVIEWED_PLACEHOLDER_PINS[path.name],"REVIEWED_HASH")
    require(datetime.fromisoformat(r["captured_at_utc"]).utcoffset()==timedelta(0),"CAPTURE_TIME")
    # Full semantic replay first, not a filtered subset.
    summary=parse("tpex","disposition",month,raw,())
    obj=prior.decode(raw)
    rows=obj["tables"][0]["data"]
    padded=[{"row_index":i,"date":prior.roc(row[1]),"name_padding_length":len(row[3])}
            for i,row in enumerate(rows)
            if row[2]=="" and row[3] and not row[3].strip(" ")]
    require(bool(padded),"REVIEWED_PADDING_NOT_FOUND")
    require(summary["source_rows"]==len(rows)==summary["candidate_rows"]+
            len(summary["no_new_notice_placeholder_dates"])+summary["outside_window_count"],"REVIEWED_CONSERVATION")
    if path.name==KNOWN_QUARANTINE_JOB:
        require(len(rows)==49 and len(padded)==6 and summary["candidate_rows"]==43 and
                [x["date"] for x in padded]==["2024-06-25","2024-06-24","2024-06-19","2024-06-14","2024-06-13","2024-06-07"],
                "JUNE_OWNER_EVIDENCE_PARITY")
    derived={k:v for k,v in r.items() if k not in ("error_type","error_code")}
    derived.update(status="PARSED",summary=summary,replayed_from_blocked_receipt=True,
                   original_receipt_unchanged=True,reviewed_padding_rows=padded)
    return derived

def review_known_quarantine(path):
    """Replay the one owner-observed failure without changing its receipt.
    Noncanonical blank-code rows remain unidentified, never normal-trading
    evidence. A derived subset is checked but not counted as a parsed job.
    """
    require(path.name==KNOWN_QUARANTINE_JOB and path.is_dir() and not p._is_reparse(path),"QUARANTINE_SCOPE")
    r=prior.decode(p.read_bounded(path/"receipt.json",p.MAX))
    require(all(r.get(k)==v for k,v in identity("tpex","disposition","2024-06").items()),"JOB_IDENTITY")
    require(r["status"]=="BLOCKED" and r["error_type"]=="ValueError" and r["error_code"]=="PLACEHOLDER_SCHEMA","QUARANTINE_RECEIPT")
    raw=p.read_bounded(path/"source.raw",p.MAX)
    require(len(raw)==r["bytes"] and p.sha(raw)==r["sha256"]==KNOWN_QUARANTINE_SHA,"QUARANTINE_HASH")
    require(datetime.fromisoformat(r["captured_at_utc"]).utcoffset()==timedelta(0),"CAPTURE_TIME")
    a,b=bounds("2024-06")
    try:
        semantic.parse("tpex",raw,a,b,history=True)
    except ValueError as e:
        require(str(e)=="PLACEHOLDER_SCHEMA","QUARANTINE_FAILURE_PARITY")
    else:
        raise ValueError("QUARANTINE_EXPECTED_FAILURE")
    obj=prior.decode(raw)
    require(obj.get("stat") in ("OK","ok") and obj.get("date")=="20240601~20240630","QUARANTINE_RESPONSE")
    ts=obj.get("tables")
    require(isinstance(ts,list) and len(ts)==1 and tuple(ts[0]["fields"])==semantic.TP,"QUARANTINE_SCHEMA")
    rows=ts[0]["data"]
    require(isinstance(rows,list) and len(rows)<=30000,"QUARANTINE_ROWS")
    keep=[]; excluded=[]
    for i,row in enumerate(rows):
        require(isinstance(row,list) and len(row)==12,"QUARANTINE_WIDTH")
        if row[2]=="" and not (row[8]=="本日無處置資料" and all(row[j]=="" for j in (3,4,5,6,7,9,10,11))):
            d=prior.roc(row[1])
            require(a<=d<=b,"QUARANTINE_DATE")
            excluded.append({"original_row_index":i,"date":d,"row":row,
                "classification":"UNIDENTIFIED_BLANK_CODE_NOT_ADMITTED"})
        else:
            keep.append(row)
    require(0<len(excluded)<=31 and len(keep)+len(excluded)==len(rows),"QUARANTINE_CONSERVATION")
    ts[0]["data"]=keep
    derived=json.dumps(obj,ensure_ascii=False,separators=(",",":"),allow_nan=False).encode("utf-8")
    summary=parse("tpex","disposition","2024-06",derived,())
    require(summary["source_rows"]==len(keep),"QUARANTINE_SUBSET_COUNT")
    return {"job":path.name,"original_sha256":r["sha256"],"original_source_rows":len(rows),
        "quarantined_rows":excluded,"quarantined_row_count":len(excluded),
        "derived_subset_sha256":p.sha(derived),"derived_subset_summary":summary,
        "original_receipt_unchanged":True,"counts_as_parsed_job":False,
        "no_absence_or_normal_trading_inference":True,"historical_coverage_verified":False}

def run(root,folder,recent,selected,out,*,allow_known_quarantine=False,replay_reviewed=False):
    root,folder,recent,out=map(lambda x:Path(x).absolute(),(root,folder,recent,out))
    require(folder.parent==recent.parent==out.parent==root and out.suffix==".json" and not out.exists(),"PRIVATE_OUTPUT")
    require(not any(p._is_reparse(x) or not x.is_dir() or (x/".git").exists() for x in (root,folder,recent,*root.parents)),"PRIVATE_ROOT")
    require(1<=len(selected)<=3 and len(set(selected))==len(selected) and all(x in months() for x in selected),"BATCH_SCOPE")
    require(not (allow_known_quarantine and replay_reviewed),"REPLAY_MODE_CONFLICT")
    fields=baseline(folder,recent)
    store=root/STORE
    store.mkdir(exist_ok=True)
    require(not p._is_reparse(store),"STORE_REPARSE")
    lock=store/".lock"
    lock.mkdir(exist_ok=False)
    try:
        expected={f"{month}-{m}-{k}":(m,k,month) for month in months() for m,k in p.URLS}
        done={};blocked=[];receipts=[];quarantined=[];recovered=[]
        for path in sorted(store.iterdir()):
            if path==lock:continue
            require(path.name in expected,"UNRECOGNIZED_STORE_ENTRY")
            try:
                if replay_reviewed and path.name in REVIEWED_PLACEHOLDER_PINS:
                    derived=replay_reviewed_placeholder(path)
                    done[path.name]=derived
                    recovered.append({"job":path.name,**derived})
                    print("REVIEWED_PLACEHOLDER_REPLAY "+json.dumps(recovered[-1],ensure_ascii=False),flush=True)
                    continue
                if allow_known_quarantine and path.name==KNOWN_QUARANTINE_JOB:
                    quarantined.append(review_known_quarantine(path))
                    print("KNOWN_QUARANTINE "+json.dumps(quarantined[-1],ensure_ascii=False),flush=True)
                    continue
                done[path.name]=read_job(path,*expected[path.name],fields)
            except Exception as e:
                blocked.append({"job":path.name,"error_type":type(e).__name__,"error_code":str(e) if re.fullmatch(r"[A-Z0-9_]+",str(e)) else "REVIEW_REQUIRED"})
        attempts=0
        for month in selected:
            for m,k in p.URLS:
                name=f"{month}-{m}-{k}"
                if blocked:break
                if name in done or any(x["job"]==name for x in quarantined):continue
                require(attempts<MAX_REQUESTS,"REQUEST_BUDGET")
                require(usage(store)+2*p.MAX<=MAX_STORE and shutil.disk_usage(root).free>=1024**3,"STORAGE_GATE")
                if attempts:time.sleep(5)
                path=store/name;path.mkdir(exist_ok=False)
                receipt=identity(m,k,month)
                attempts+=1
                try:
                    raw=fetch(m,k,month)
                    with (path/"source.raw").open("xb") as f:f.write(raw)
                    require(p.read_bounded(path/"source.raw",p.MAX)==raw,"RAW_READBACK")
                    receipt.update(bytes=len(raw),sha256=p.sha(raw),captured_at_utc=datetime.now(timezone.utc).isoformat())
                    receipt.update(summary=parse(m,k,month,raw,fields),status="PARSED")
                except Exception as e:
                    receipt.update(status="BLOCKED",error_type=type(e).__name__,error_code=str(e) if re.fullmatch(r"[A-Z0-9_]+",str(e)) else "REVIEW_REQUIRED")
                    blocked.append({"job":name,"error_type":receipt["error_type"],"error_code":receipt["error_code"]})
                p.write_json(path/"receipt.json",receipt)
                receipts.append(receipt)
                if receipt["status"]=="PARSED":done[name]=read_job(path,m,k,month,fields)
                print(name,receipt["status"],flush=True)
            if blocked:break
        totals={m+"/"+k:sum(r["market"]==m and r["kind"]==k for r in done.values()) for m,k in p.URLS}
        report={"status":"V107D_BATCH_BLOCKED" if blocked else "V107D_BATCH_PARTIAL_QUARANTINE" if quarantined else "V107D_BATCH_COMPLETE","selected_months":selected,
            "requested_months_total":len(months()),"total_source_month_jobs":len(expected),
            "parsed_source_month_jobs":len(done),"parsed_months_by_source":totals,
            "all_four_parsed_months":sum(all(f"{month}-{m}-{k}" in done for m,k in p.URLS) for month in months()),
            "http_request_attempts":attempts,"new_receipts":receipts,"blocked":blocked,
            "quarantined_source_month_jobs":len(quarantined),"quarantine_reviews":quarantined,
            "recovered_source_month_jobs":len(recovered),"recovered_receipts":recovered,
            "store_bytes":usage(store),"max_store_bytes":MAX_STORE,"no_automatic_retries":True,
            "cross_month_duplicate_events_not_yet_reconciled":True,"raw_receipt_hash_not_independent_authentication":True,
            "historical_coverage_verified":False,"publication_vintage_verified":False,"historical_roster_verified":False,
            "approved_disposition_rows":0,"approved_training_rows":0,"model_release":"BLOCKED",
            "trade_authorized":False,"production_neon_writes":0,"line_messages_sent":0}
        p.write_json(out,report)
        return report
    finally:
        lock.rmdir()

def main():
    ap=argparse.ArgumentParser(description=__doc__)
    for n in ("root","folder","recent","output"):ap.add_argument("--"+n,type=Path,required=True)
    ap.add_argument("--month",action="append",required=True)
    ap.add_argument("--continue-with-known-quarantine",action="store_true")
    ap.add_argument("--replay-reviewed-placeholders",action="store_true")
    a=ap.parse_args()
    report=run(a.root,a.folder,a.recent,a.month,a.output,allow_known_quarantine=a.continue_with_known_quarantine,replay_reviewed=a.replay_reviewed_placeholders)
    print(json.dumps(report,ensure_ascii=False,indent=2,allow_nan=False))
    print(a.output)

if __name__=="__main__":main()
