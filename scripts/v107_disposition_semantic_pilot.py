"""V107C: exact disposition schemas, preserved announcement/effective intervals.

Retrospective candidates only. Retrieval time is not historical publication
time, no absence inference, no admission to V105B as verified observations.
"""
import argparse
from collections import Counter
from datetime import date,datetime,timezone
from pathlib import Path
import json
import re
import shutil
import unicodedata
from scripts import v107_disposition_source_pilot as p
from scripts import v107_disposition_schema_replay as prior

require=p.require
TW=("編號","公布日期","證券代號","證券名稱","累計","處置條件","處置起迄時間","處置措施","處置內容","備註")
TP=("編號","公布日期","證券代號","證券名稱","累計","處置起訖時間","處置原因","處置措施","處置內容","收盤價","本益比"," ")
RECENT=p.WINDOWS[1]
DIGITS={"一":1,"二":2,"三":3,"四":4,"五":5,"六":6,"七":7,"八":8,"九":9,"十":10,"二十":20,"十二":12}

def num(x):
    return int(x) if x.isascii() and x.isdecimal() else DIGITS.get(x)

def measures(text):
    t=unicodedata.normalize("NFKC",text)
    m=re.findall(r"每\s*([0-9]+|[一二三四五六七八九十]+)\s*分鐘\s*撮合一次",t)
    minutes={num(x) for x in m}
    interval=next(iter(minutes)) if len(minutes)==1 and None not in minutes else None
    if interval is not None and not 1<=interval<=1440:
        interval=None
    precollect="收取全部之買進價金或賣出證券" in t
    # Distinguish scope, never infer no restriction from missing words.
    threshold=re.findall(r"單筆達\s*([0-9]+|[一二三四五六七八九十]+)\s*交易單位或多筆累積達\s*([0-9]+|[一二三四五六七八九十]+)\s*交易單位",t)
    # Thirty is common in written Chinese; recognize it explicitly.
    def units(x):
        return 30 if x=="三十" else num(x)
    limits={(units(a),units(b)) for a,b in threshold}
    limit=next(iter(limits)) if len(limits)==1 else (None,None)
    scope="UNKNOWN"
    if precollect and "所有投資人每日委託買賣" in t and not threshold:
        scope="ALL_ORDERS_TEXT"
    elif precollect and all(x is not None and x>0 for x in limit):
        scope="THRESHOLD_TEXT"
    return {"matching_minutes_candidate":interval,
            "precollection_text_observed":True if precollect else None,
            "precollection_scope_candidate":scope,
            "single_order_units_candidate":limit[0] if scope=="THRESHOLD_TEXT" else None,
            "daily_cumulative_units_candidate":limit[1] if scope=="THRESHOLD_TEXT" else None,
            "full_credit_collateral_text_observed":True if re.search(r"收足融資自備款或融券保證金",t) else None,
            "exceptions_and_actual_execution_not_verified":True}

def parse(m,raw,start,end,*,history=False):
    require(m in ("twse","tpex"),"SCOPE")
    if history:
        a,b=date.fromisoformat(start),date.fromisoformat(end)
        require(a.isoformat()==start and b.isoformat()==end and 0<=(b-a).days<=30 and a.month==b.month and a.year==b.year and "2021-11-23"<=start<=end<="2026-11-27","HISTORY_SCOPE")
    else:
        require((start,end) in p.WINDOWS,"SCOPE")
    obj=prior.decode(raw)
    require(obj.get("stat") in ("OK","ok"),"SOURCE_STATUS")
    if m=="twse":
        t=obj; fields=TW
        title=t.get("title","")
        want="公布處置有價證券資訊 ("+str(int(start[:4])-1911)+"/"+start[5:].replace("-","/")+" 至 "+str(int(end[:4])-1911)+"/"+end[5:].replace("-","/")+")"
        require(isinstance(title,str) and title.startswith(want),"DATE_TITLE")
    else:
        require(obj.get("date")==start.replace("-","")+"~"+end.replace("-",""),"DATE_ECHO")
        ts=obj.get("tables")
        require(isinstance(ts,list) and len(ts)==1 and isinstance(ts[0],dict),"TABLE_SCOPE")
        t=ts[0]; fields=TP
        require(t.get("title")=="上櫃處置有價證券","TITLE")
    require(tuple(t.get("fields",()))==fields,"EXACT_DISPOSITION_FIELDS")
    rows=t.get("data")
    require(isinstance(rows,list) and len(rows)<=30000,"ROWS")
    candidates=[]; placeholders=[]; outside=[]; seen=set()
    for i,row in enumerate(rows):
        require(isinstance(row,list) and len(row)==len(fields),"ROW_WIDTH")
        d=prior.roc(row[1])
        sid=row[2]
        require(isinstance(sid,str),"CODE")
        if sid=="":
            # Owner-observed TPEx display padding affects only the name
            # column. Preserve all raw fields; require the exact no-new-
            # notice text and empty remaining fields. Never infer clearance.
            valid=(m=="tpex" and row[8]=="本日無處置資料" and
                   isinstance(row[3],str) and not row[3].strip(" ") and
                   all(row[j]=="" for j in (4,5,6,7,9,10,11)))
            if not valid:
                print("DISPOSITION_PLACEHOLDER_REVIEW "+json.dumps(
                    {"market":m,"row_index":i,"row":row},ensure_ascii=False),flush=True)
            require(valid,"PLACEHOLDER_SCHEMA")
            require(start<=d<=end,"PLACEHOLDER_DATE")
            placeholders.append(d);continue
        require(bool(re.fullmatch(r"[0-9A-Z]+",sid)),"CODE")
        interval=row[6] if m=="twse" else row[5]
        reason=row[5] if m=="twse" else row[6]
        require(isinstance(interval,str),"INTERVAL")
        parts=unicodedata.normalize("NFKC",interval).split("~")
        require(len(parts)==2,"INTERVAL")
        a,b=map(prior.roc,parts)
        require(d<=a<=b,"INTERVAL_ORDER")
        require(all(isinstance(row[j],str) and row[j].strip() for j in (3,7,8)) and isinstance(reason,str) and reason.strip(),"NOTICE_TEXT")
        key=(sid,d,a,b,row[7])
        require(key not in seen,"DUPLICATE_NOTICE_IDENTITY")
        seen.add(key)
        overlaps=a<=end and b>=start
        announced=start<=d<=end
        candidate={"market":m,"stock_id":sid,"announcement_date":d,
            "scheduled_start":a,"scheduled_end":b,"reason":reason,"measure":row[7],
            "raw_row_index":i,"raw_row_sha256":p.sha(json.dumps(row,ensure_ascii=False,separators=(",",":")).encode()),
            "announcement_in_window":announced,"scheduled_interval_overlaps_window":overlaps,
            "eligible_four_digit_candidate":bool(re.fullmatch(r"[1-9][0-9]{3}",sid)) and sid not in ("1589","1808"),
            "historical_available_at":None,**measures(row[8])}
        if not announced and not overlaps:
            outside.append(candidate)
        else:
            candidates.append(candidate)
    require(len(rows)==len(candidates)+len(placeholders)+len(outside),"CONSERVATION")
    return {"market":m,"start":start,"end":end,"source_rows":len(rows),
            "candidate_rows":len(candidates),"outside_window_rows":outside,
            "no_new_notice_placeholder_dates":placeholders,
            "carry_in_overlap_rows":sum(x["announcement_date"]<start and x["scheduled_interval_overlaps_window"] for x in candidates),
            "four_digit_candidates":sum(x["eligible_four_digit_candidate"] for x in candidates),
            "matching_minutes_counts":dict(Counter(str(x["matching_minutes_candidate"]) for x in candidates)),
            "candidates":candidates,"empty_announcement_not_normal_trading":True,
            "scheduled_end_not_actual_end_certification":True,"historical_coverage_verified":False}

def run(folder,out,retrieve=False):
    folder=Path(folder).absolute();out=Path(out).absolute()
    require(out.parent==folder.parent and not out.exists() and not out.is_symlink(),"OUTPUT_SCOPE")
    parent=prior.run(folder)
    require(parent["verified_raw_receipts"]==7,"PARENT_REPLAY")
    require(shutil.disk_usage(folder.parent).free>=1024**3,"FREE_SPACE")
    out.mkdir(exist_ok=False)
    results=[]; failures=[]
    for r in parent["results"]:
        if r["kind"]!="disposition":continue
        m,a,b=r["market"],r["start"],r["end"]
        raw=p.read_bounded(folder/(m+"-disposition-"+a+".raw"),p.MAX)
        require(p.sha(raw)==r["sha256"],"RAW_HASH")
        try:
            results.append(parse(m,raw,a,b))
        except Exception as e:
            failures.append({"market":m,"start":a,"end":b,"error_type":type(e).__name__,
                "error_code":str(e) if re.fullmatch(r"[A-Z0-9_]+",str(e)) else "REVIEW_REQUIRED"})
    receipt=None
    if retrieve and not failures:
        a,b=RECENT;url,params=p.job("tpex","disposition",a,b)
        receipt={"market":"tpex","kind":"disposition","start":a,"end":b,"url":url,"params":params}
        try:
            raw=p.fetch("tpex","disposition",a,b)
            receipt.update(captured_at_utc=datetime.now(timezone.utc).isoformat(),sha256=p.sha(raw),bytes=len(raw))
            path=out/"tpex-disposition-2026-11-23.raw"
            with path.open("xb") as f:f.write(raw)
            require(p.read_bounded(path,p.MAX)==raw,"RAW_READBACK")
            results.append(parse("tpex",raw,a,b))
            receipt["status"]="SEMANTIC_CANDIDATES_PARSED"
        except Exception as e:
            receipt.update(status="BLOCKED_SOURCE_REVIEW",error_type=type(e).__name__,
                error_code=str(e) if re.fullmatch(r"[A-Z0-9_]+",str(e)) else "REVIEW_REQUIRED")
        p.write_json(out/"recent-receipt.json",receipt)
    report={"status":"V107C_DISPOSITION_CANDIDATE_PILOT_COMPLETE" if len(results)==4 else "V107C_PARTIAL_REPLAY",
        "verified_parent_receipts":7,"results":results,"recent_receipt":receipt,
        "offline_parse_failures":failures,"http_request_attempts":int(receipt is not None),"historical_coverage_verified":False,
        "historical_publication_vintage_verified":False,"historical_roster_verified":False,
        "approved_disposition_rows":0,"approved_training_rows":0,"trade_authorized":False,
        "model_release":"BLOCKED","production_neon_writes":0,"line_messages_sent":0}
    p.write_json(out/"report.json",report)
    return report

def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--folder",type=Path,required=True)
    ap.add_argument("--output",type=Path,required=True)
    ap.add_argument("--retrieve-one",action="store_true")
    a=ap.parse_args()
    report=run(a.folder,a.output,a.retrieve_one)
    summary={**report,"results":[{**{k:v for k,v in x.items() if k not in ("candidates","outside_window_rows")},
        "outside_window_count":len(x["outside_window_rows"])} for x in report["results"]]}
    print(json.dumps(summary,ensure_ascii=False,indent=2,allow_nan=False))
    print(a.output/"report.json")

if __name__=="__main__":
    main()
