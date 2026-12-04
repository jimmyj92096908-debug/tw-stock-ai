"""V110I: month-context date and paired index schema inspection of immutable TPEx pilot files."""
import argparse
import csv
from collections import Counter
from datetime import date
from decimal import Decimal
import io
import json
from pathlib import Path
import re
from scripts import v110_tpex_sector_source_pilot as h
from scripts.v110_resumable_sector_history import decode

p=h.p
require=h.require
PARENT_SHA="f546af0811e8c0b0761d3c35ba190a9bc76192cd694dc11aa447da724b030cd6"

def norm(s):
    return re.sub(r"\s+","",s)

def parse(raw,month,calendar):
    old=h.inspect(raw,month,calendar)
    rows=list(csv.reader(io.StringIO(raw.decode(old["encoding"]),newline=""),strict=True))
    expected={d for d in calendar if d.startswith(month+"-")}
    y,m=map(int,month.split("-"))
    markers=[i for i,r in enumerate(rows) if r and norm(r[0])=="日期Day"]
    require(len(markers)==1,"DAY_MARKER")
    marker=markers[0]
    meta=rows[:marker]
    months=[(int(a)+1911,int(b)) for r in meta for cell in r
            for a,b in re.findall(r"民國(\d{2,3})年(\d{1,2})月",norm(cell))]
    require(bool(months) and set(months)=={(y,m)},"MONTH_CONTEXT")
    heads=[r for r in meta if r and norm(r[0])=="指數種類"]
    bases=[r for r in meta if r and norm(r[0])=="基期Base"]
    require(len(heads)==len(bases)==1,"HEADER_OR_BASE")
    head,base=heads[0],bases[0]
    require(len(head)==len(base) and len(head)>2,"HEADER_WIDTH")
    cols=[];labels=set()
    for i in range(1,len(head)):
        label=norm(head[i])
        if not label:continue
        require(label.endswith("指數"),"INDEX_HEADER")
        kind="total_return" if label.endswith("報酬指數") else "price"
        stem=label[:-4] if kind=="total_return" else label[:-2]
        require(bool(stem) and (stem,kind) not in labels and bool(base[i].strip()),"INDEX_DUPLICATE_OR_BASE")
        labels.add((stem,kind))
        cols.append({"column":i+1,"raw_label":head[i],"label":label,"stem":stem,"kind":kind,"base":base[i]})
    require(bool(cols) and {s for s,k in labels if k=="price"}=={s for s,k in labels if k=="total_return"},"INDEX_PAIR")
    dates=[];unknown=[];footers=[];blank_columns=set(range(1,len(head)))-{z["column"]-1 for z in cols}
    count={z["label"]:Counter() for z in cols}
    sample=[]
    for i,r in enumerate(rows[marker+1:],marker+2):
        if not r or not any(x.strip() for x in r):continue
        token=r[0].strip()
        md=re.fullmatch(r"(\d{1,2})/(\d{1,2})",token)
        full=h.date_cell(token)
        if md:
            mm,dd=map(int,md.groups())
            try:full=date(y,mm,dd).isoformat()
            except ValueError:raise ValueError("INVALID_DAY")
        if full is None:
            require(not re.match(r"^\d",token),"UNRECOGNIZED_DATE")
            footers.append({"row":i,"cells":r})
            continue
        require(full.startswith(month+"-"),"WRONG_MONTH")
        require(len(r)==len(head),"DATA_WIDTH")
        require(all(not r[j].strip() for j in blank_columns),"UNLABELED_DATA")
        dates.append(full)
        for z in cols:
            value=r[z["column"]-1].strip()
            if not value:
                k="blank"
            elif re.fullmatch(r"(?:\d+|\d{1,3}(?:,\d{3})+)(?:\.\d+)?",value) and Decimal(value.replace(",",""))>0:
                k="positive_numeric"
            else:
                k="unreviewed_token"
                unknown.append({"date":full,"label":z["label"],"value":value})
            count[z["label"]][k]+=1
        if full in expected and len(sample)<1:sample.append({"date":full,"cells":r})
    require(dates==sorted(set(dates)),"DATE_ORDER_OR_DUPLICATE")
    missing=sorted(expected-set(dates))
    outside=sorted(set(dates)-expected)
    # First/last months may include real sessions outside the research window.
    require(bool(calendar),"CALENDAR")
    extra=[d for d in outside if min(calendar)<=d<=max(calendar)]
    matched=sorted(expected&set(dates))
    return {"month":month,"status":"DATE_MATCHED_VALUE_REVIEW" if not (missing or extra) else "SOURCE_REVIEW",
        "sha256":p.sha(raw),"bytes":len(raw),"reference_dates":len(expected),"matched_dates":len(matched),
        "missing_dates":missing,"outside_reference_dates":outside,"unexpected_in_window_dates":extra,
        "monthly_date_rows":len(dates),"first_date":min(dates,default=None),"last_date":max(dates,default=None),
        "price_columns":sum(z["kind"]=="price" for z in cols),
        "total_return_columns":sum(z["kind"]=="total_return" for z in cols),
        "columns":[{**z,"value_counts":dict(count[z["label"]])} for z in cols],
        "unreviewed_token_count":len(unknown),"unreviewed_tokens":unknown[:40],"footer_rows":footers,
        "matched_row_sample":sample,"source_origin_authenticated":False,"sector_price_rows_admitted":0,
        "sector_total_return_rows_admitted":0}

def run(root,archive,inputs,parent):
    root,archive,inputs,parent=map(lambda x:Path(x).absolute(),(root,archive,inputs,parent))
    require(parent.parent==root and not p._is_reparse(parent),"PARENT_SCOPE")
    raw=p.read_bounded(parent,8*1024*1024)
    require(p.sha(raw)==PARENT_SHA,"V110H_PARENT_SHA")
    r=decode(raw)
    require(r["status"]=="V110H_TPEX_SECTOR_SCHEMA_REVIEW" and r["pilot_months"]==3
        and r["pilot_reference_dates"]==46 and r["pilot_matched_dates"]==0
        and r["model_release"]=="BLOCKED","PARENT_GATE")
    require(json.loads(json.dumps(h.run(root,archive,inputs),ensure_ascii=False))==r,"V110H_REPLAY_PARITY")
    ref=h.g.gate(archive)
    cal=sorted({row["date"] for row in ref["rows"]})
    reports=[]
    for month in h.MONTHS:
        path=inputs/(month+".csv")
        require(path.is_file() and not p._is_reparse(path),"INPUT_FILE")
        data=p.read_bounded(path,h.MAX_BYTES)
        prior=next(z for z in r["reports"] if z["month"]==month)
        require(p.sha(data)==prior["sha256"] and len(data)==prior["bytes"],"SOURCE_PARITY")
        try:result=parse(data,month,cal)
        except (ValueError,csv.Error) as exc:
            result={"month":month,"status":"SOURCE_REVIEW","sha256":prior["sha256"],
                "reference_dates":sum(d.startswith(month+"-") for d in cal),"matched_dates":0,
                "reason":str(exc)}
        reports.append(result)
    return {"status":"V110I_MONTH_CONTEXT_RESEARCH_COMPLETE" if all(z["status"]=="DATE_MATCHED_VALUE_REVIEW" for z in reports)
            else "V110I_SOURCE_REVIEW",
        "parent_sha256":PARENT_SHA,"archive_sha256":h.g.ARCHIVE_SHA,"reference_sessions":len(cal),
        "pilot_months":len(reports),"date_matched_months":sum(z["status"]=="DATE_MATCHED_VALUE_REVIEW" for z in reports),
        "pilot_reference_dates":sum(z["reference_dates"] for z in reports),
        "pilot_matched_dates":sum(z["matched_dates"] for z in reports),"reports":reports,
        "source_origin_authenticated":False,"sector_price_rows_admitted":0,"sector_total_return_rows_admitted":0,
        "historical_sector_membership_verified":False,"historical_availability_verified":False,
        "tpex_sector_history_verified":False,"approved_training_rows":0,"approved_total_return_rows":0,
        "model_fit_runs":0,"http_requests":0,"production_neon_writes":0,"line_messages_sent":0,
        "trade_authorized":False,"model_release":"BLOCKED"}

def main():
    ap=argparse.ArgumentParser(description=__doc__)
    for n in ("root","archive","inputs","parent","output"):ap.add_argument("--"+n,type=Path,required=True)
    x=ap.parse_args()
    require(x.output.absolute().parent==x.root.absolute() and x.output.suffix==".json"
        and not x.output.exists() and not x.output.is_symlink(),"OUTPUT_SCOPE")
    r=run(x.root,x.archive,x.inputs,x.parent)
    p.write_json(x.output,r)
    print(json.dumps(r,ensure_ascii=False,indent=2,allow_nan=False));print(x.output)

if __name__=="__main__":main()
