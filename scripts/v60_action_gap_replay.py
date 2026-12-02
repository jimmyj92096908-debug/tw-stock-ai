"""Replay the eight saved monthly responses and compare with reviewed action notices.
Notice references are manually reviewed research evidence, not authenticated source archives.
"""
import argparse
from collections import Counter
from datetime import datetime,timezone
import hashlib
import json
from pathlib import Path
from scripts.v51_continuation_seed import _is_reparse,read_bounded
from scripts.v51_issuer_3416_cash_capture import write_json
from scripts.v51_issuer_depth import load_frozen_calendar
from scripts.v60_validation_gap_plan import collect
from scripts.v60_validation_monthly_pilot import PARENT_SHA,FOLDER,URL,MAX_BYTES,targets,inspect

# Inclusive stop intervals; dates are retrospective notice-review candidates only.
NOTICES={
"2371":("2025-06-12","2025-06-20","cash_reduction","issuer_notice_reprint","https://goodinfo.tw/tw/StockAnnounceDetail.asp?CLAIM_TIME=2025%2F05%2F15+22%3A30%3A38&STOCK_ID=2371"),
"2101":("2025-09-04","2025-09-12","cash_reduction","issuer_notice_reprint","https://goodinfo.tw/tw/StockAnnounceDetail.asp?CLAIM_TIME=2025%2F07%2F17+15%3A39%3A25&STOCK_ID=2101"),
"2832":("2025-10-22","2025-10-31","cash_reduction","exchange_notice_review","https://accessibility.twse.com.tw/zh/announcement/announcement/detail.html?id=C76257119FFC11F0AC832D9568472C08"),
"6120":("2025-09-18","2025-09-26","cash_reduction","issuer_notice_reprint","https://goodinfo.tw/tw/StockAnnounceDetail.asp?CLAIM_TIME=2025%2F09%2F02+14%3A06%3A11&STOCK_ID=6120"),
"2025":("2025-02-05","2025-02-11","capital_reduction","issuer_notice_reprint","https://goodinfo.tw/tw/StockAnnounceDetail.asp?CLAIM_TIME=2024%2F12%2F30+18%3A57%3A14&STOCK_ID=2025"),
"2327":("2025-08-14","2025-08-22","par_value_change","issuer_notice_reprint","https://goodinfo.tw/tw/StockAnnounceDetail.asp?CLAIM_TIME=2025%2F07%2F29+16%3A24%3A57&STOCK_ID=2327"),
"4414":("2025-07-03","2025-07-11","capital_reduction","issuer_notice_reprint","https://goodinfo.tw/tw/StockAnnounceDetail.asp?CLAIM_TIME=2025%2F05%2F09+19%3A33%3A07&STOCK_ID=4414"),
"9927":("2025-11-13","2025-11-21","cash_reduction","issuer_notice_reprint","https://goodinfo.tw/tw/StockAnnounceDetail.asp?CLAIM_TIME=2025%2F10%2F16+16%3A35%3A22&STOCK_ID=9927"),
}
ORDER=("2371","2101","2832","6120","2025","2327","4414","9927")
COUNTS=(5,7,7,7,4,7,7,7)

def classify(job,outcomes):
    s=job["stock_id"]
    start,end,kind,level,url=NOTICES[s]
    if set(outcomes)!=set(job["dates"]):
        raise ValueError("ACTION_OUTCOME_SCOPE")
    return [{"market":"twse","stock_id":s,"date":d,"notice_start":start,"notice_end":end,
        "action_kind":kind,"notice_evidence_level":level,"notice_url":url,
        "status":"NOTICE_INTERVAL_AND_MONTHLY_ABSENCE_MATCH" if start<=d<=end and
        outcomes[d]=={"status":"NO_ROW"} else "REVIEW_REQUIRED",
        "approved_price_repair":False,"historical_notice_vintage_verified":False}
        for d in job["dates"]]

def read(root,path,limit):
    if path.parent!=root or _is_reparse(path) or not path.is_file():
        raise ValueError("ACTION_SOURCE_PATH")
    return read_bounded(path,limit)

def verify_capture(job,body,receipt,entry):
    s,m=job["stock_id"],job["month"]
    expected={"source_url":URL,"stock_id":s,"month":m,
        "params":{"response":"json","date":m.replace("-","")+"01","stockNo":s},
        "raw_sha256":hashlib.sha256(body).hexdigest(),"size":len(body),
        "captured_at_utc":receipt["captured_at_utc"],"parent_report_sha256":PARENT_SHA}
    stamp=datetime.fromisoformat(receipt["captured_at_utc"])
    if receipt!=expected or stamp.utcoffset() is None or not datetime.fromisoformat("2026-12-01T00:00:00+00:00")<=stamp<=datetime.now(timezone.utc):
        raise ValueError("ACTION_RECEIPT")
    outcomes=inspect(body,job)
    if entry!={**job,"receipt":receipt,"outcomes":outcomes}:
        raise ValueError("ACTION_REPLAY_PARITY")
    return classify(job,outcomes)

def run(root,calendar):
    if any(_is_reparse(p) or not p.is_dir() for p in (root,*root.parents)):
        raise ValueError("ACTION_ROOT")
    raw=read(root,root/"v60-validation-label-audit-20261202.json",2*1024*1024)
    if hashlib.sha256(raw).hexdigest()!=PARENT_SHA:
        raise ValueError("ACTION_PARENT_PIN")
    groups,refs,edges=collect(json.loads(raw),calendar)
    expected={(r["stock_id"],r["month"]):r for r in targets(groups,refs,edges)}
    folder=root/FOLDER
    if _is_reparse(folder) or not folder.is_dir():
        raise ValueError("ACTION_FOLDER")
    plan=json.loads(read(folder,folder/"plan.json",1024*1024))
    report=json.loads(read(folder,folder/"report.json",1024*1024))
    jobs=plan["selected_jobs"]
    if (plan["status"]!="V60_TWSE_MONTHLY_PILOT_PLAN_COMPLETE" or plan["parent_report_sha256"]!=PARENT_SHA
        or tuple(j["stock_id"] for j in jobs)!=ORDER or tuple(len(j["dates"]) for j in jobs)!=COUNTS
        or any(expected.get((j["stock_id"],j["month"]))!=j for j in jobs)
        or report.get("status")!="V60_TWSE_MONTHLY_PILOT_COMPLETE"
        or report.get("selected_jobs")!=jobs or report.get("parent_report_sha256")!=PARENT_SHA
        or report.get("http_request_attempts")!=8 or report.get("outcome_counts")!={"NO_ROW":51}
        or len(report["evidence"])!=8):
        raise ValueError("ACTION_PILOT_PIN")
    rows=[];hashes={}
    for j,entry in zip(jobs,report["evidence"]):
        stem=f'twse-{j["stock_id"]}-{j["month"]}'
        body=read(folder,folder/(stem+".response.json"),MAX_BYTES)
        receipt=json.loads(read(folder,folder/(stem+".receipt.json"),16384))
        rows.extend(verify_capture(j,body,receipt,entry))
        hashes[stem]=receipt["raw_sha256"]
    keys={(r["market"],r["stock_id"],r["date"]) for r in rows}
    counts=Counter(r["status"] for r in rows)
    if len(keys)!=51 or len(rows)!=51 or counts!={"NOTICE_INTERVAL_AND_MONTHLY_ABSENCE_MATCH":51}:
        raise ValueError("ACTION_COUNTS")
    return {"status":"V60_FIRST_ACTION_GAP_REPLAY_COMPLETE","parent_report_sha256":PARENT_SHA,
        "monthly_response_sha256":hashes,"replayed_responses":8,"matched_gap_keys":51,
        "matched_entry_or_exit_keys":len(keys&edges),
        "affected_labels_with_at_least_one_match":len(set().union(*(refs[k] for k in keys))),
        "unreviewed_gap_keys":len(refs)-len(keys),"evidence_level_counts":dict(Counter(r["notice_evidence_level"] for r in rows)),
        "rows":rows,"notice_bodies_not_archived":True,"receipt_origin_independently_authenticated":False,
        "historical_notice_vintage_verified":False,"no_fabricated_prices":True,"no_halt_execution_policy_approved":True,
        "approved_new_rows":0,"approved_training_rows":0,"model_fit_runs":0,"http_requests":0,
        "production_neon_writes":0,"line_messages_sent":0,"model_release":"BLOCKED","trade_authorized":False}

def main():
    p=argparse.ArgumentParser(description=__doc__)
    for n in ("root","calendar-supplement","output"):
        p.add_argument("--"+n,type=Path,required=True)
    a=p.parse_args()
    if a.output.parent.resolve()!=a.root.resolve() or a.output.suffix!=".json":
        raise ValueError("ACTION_OUTPUT")
    try:
        a.output.lstat()
    except FileNotFoundError:
        pass
    else:
        raise ValueError("ACTION_OUTPUT_EXISTS")
    cal=load_frozen_calendar(a.root,a.calendar_supplement)
    if cal[-1]!="2026-11-27":
        raise ValueError("ACTION_CALENDAR")
    r=run(a.root,cal)
    write_json(a.output,r)
    print(json.dumps({k:v for k,v in r.items() if k!="rows"},indent=2,allow_nan=False))

if __name__=="__main__":
    main()
