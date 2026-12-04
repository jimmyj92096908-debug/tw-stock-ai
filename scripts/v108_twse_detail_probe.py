"""Bounded official TWSE historical ex-event detail pilot; no model admission."""
import argparse
from datetime import datetime,timezone
from pathlib import Path
import json
import re
import shutil
import time
import requests
from scripts import v108_twse_dividend_preview_probe as f

p=f.p
e=f.e
require=p.require
URL="https://www.twse.com.tw/rwd/zh/exRight/TWT49UDetail"
PARENT_SHA="1e684ef893e4b71fb1f6f941c298af94f0a7ce0c392e32eca04b41815e9061d8"
SAME_RESPONSE="21e613425691d69e013d128bc16b70fb2fa786c8a9e3e4d471079e34d52322e8"
PLAN=(("twse","1101","2022-07-21","MIXED_OR_UNKNOWN"),
      ("twse","1101","2023-07-11","CASH_DIVIDEND_CANDIDATE"),
      ("twse","1210","2022-08-30","RIGHTS_CANDIDATE"),
      ("twse","2330","2022-03-16","CASH_DIVIDEND_CANDIDATE"),
      ("twse","2330","2022-06-16","CASH_DIVIDEND_CANDIDATE"))
MAX=f.MAX
CASH="(每股配發現金股利)除息"

def gate(folder):
    raw=p.read_bounded(folder/"report.json",p.MAX)
    require(p.sha(raw)==PARENT_SHA,"V108F_PARENT_SHA")
    x=e.d.c.decode(raw)
    require(x["status"]=="V108F_TWSE_PREVIEW_PROBE_COMPLETE"
        and x["parent_report_sha256"]==f.PARENT_SHA and x["economics_candidate_sha256"]==e.PIN
        and x["http_request_attempts"]==4 and x["total_twse_ex_targets"]==4586
        and x["matched_candidate_identities"]==x["numeric_candidate_identities"]==0
        and x["approved_training_rows"]==x["approved_total_return_rows"]==0
        and x["production_neon_writes"]==x["line_messages_sent"]==0 and x["model_release"]=="BLOCKED"
        and len(x["results"])==4,"PARENT_GATE")
    for (lo,hi),rec in zip(f.PLAN,x["results"]):
        require(rec["start"]==lo and rec["end"]==hi and rec["response_sha256"]==SAME_RESPONSE
            and rec["source_rows"]==64 and rec["outside_window_rows"]==(0 if lo=="2026-12-01" else 64),"PROBE_PARITY")
        raw=p.read_bounded(folder/(lo[:7]+".raw.json"),MAX)
        require(len(raw)==rec["bytes"] and p.sha(raw)==SAME_RESPONSE,"PREVIEW_RAW_HASH")

def params(ident):
    return {"STK_NO":ident[1],"T1":ident[2].replace("-",""),"response":"json"}

def fetch(ident):
    with requests.get(URL,params=params(ident),headers={"Accept":"application/json","User-Agent":"TwStockResearch/1.0"},
                      timeout=(10,35),stream=True,allow_redirects=False) as r:
        require(r.status_code==200,"HTTP_STATUS")
        data=bytearray()
        for chunk in r.iter_content(65536):
            data.extend(chunk);require(len(data)<=MAX,"RESPONSE_CAP")
    return bytes(data)

def normalize(x):
    require(isinstance(x,str),"HEADER_TYPE")
    return re.sub(r"\s+|<br\s*/?>","",x,flags=re.I).replace("（","(").replace("）",")")

def profile(raw,ident):
    obj=e.d.c.decode(raw);require(isinstance(obj,dict),"OBJECT")
    base={"source_stat":obj.get("stat"),"identity":list(ident),"historical_available_at":None,
          "entitlement_verified":False,"model_admitted":False,"response_date_verified":False}
    if obj.get("stat")!="OK":return {**base,"status":"UNVERIFIED_STATUS"}
    fields=obj.get("fields");rows=obj.get("data")
    require(isinstance(fields,list) and isinstance(rows,list) and len(rows)<=20,"SCHEMA")
    headers=list(map(normalize,fields))
    require(len(set(headers))==len(headers) and all(headers),"HEADER_COLLISION")
    base.update({"fields":fields,"source_rows":len(rows),"title":obj.get("title")})
    if len(rows)!=1:return {**base,"status":"ROW_COUNT_REVIEW"}
    row=rows[0];require(isinstance(row,list) and len(row)==len(fields),"ROW_WIDTH")
    d=dict(zip(headers,row))
    codes=[d[k] for k in ("股票代號","證券代號") if k in d]
    require(len(codes)==1 and isinstance(codes[0],str),"CODE_FIELD")
    if codes[0].strip()!=ident[1]:return {**base,"status":"ISSUER_MISMATCH"}
    # Only an explicit recognized event date field may prove response date.
    dates=[]
    for k in ("除權除息日期","除權息日期","除權日期","除息日期"):
        if k in d:dates.append(e.d.a.receipt._parse_official_event_date(d[k],market="twse",kind="ex",symbol=ident[1]).isoformat())
    if dates and any(z!=ident[2] for z in dates):return {**base,"status":"DATE_MISMATCH"}
    base["response_date_verified"]=bool(dates)
    # Exact source amount is not inferred from reference-price difference.
    cash=e.number(str(d.get(CASH,"")))
    return {**base,"status":"EXPLICIT_CASH_FIELD_CANDIDATE" if cash is not None else "AMOUNT_SCHEMA_REVIEW",
            "cash_per_share_candidate":None if cash is None else format(cash,"f"),
            "observed_detail_field_names":headers}

def run(root,parent,ledger,out,*,fetcher=fetch,pause=time.sleep):
    root,parent,ledger,out=map(lambda x:Path(x).absolute(),(root,parent,ledger,out))
    require(root==parent.parent==ledger.parent==out.parent and not out.exists()
        and not out.is_symlink() and out.name.startswith("v108g-detail-")
        and not any(p._is_reparse(x) or not x.is_dir() or (x/".git").exists() for x in (root,parent,ledger,*root.parents)),"PRIVATE_SCOPE")
    gate(parent);rows=e.load(ledger)
    targets={tuple(x["identity"]):x for x in rows}
    require(len(PLAN)==5 and all(i in targets and targets[i]["status"]=="DETAIL_POINTER_ONLY"
        and targets[i]["variants"][0]["candidate"]["detail_query_date_candidate"]==i[2] for i in PLAN),"TARGET_SCOPE")
    require(shutil.disk_usage(root).free>=1024**3,"FREE_DISK")
    out.mkdir(exist_ok=False);reports=[]
    for ident in PLAN:
        if reports:pause(5)
        rec={"identity":list(ident),"source":URL,"params":params(ident)}
        try:
            raw=fetcher(ident);require(isinstance(raw,bytes) and 0<len(raw)<=MAX,"RESPONSE_CAP")
            rec.update({"captured_at_utc":datetime.now(timezone.utc).isoformat(),"response_sha256":p.sha(raw),"bytes":len(raw)})
            stem=ident[1]+"-"+ident[2];path=out/(stem+".raw.json")
            with path.open("xb") as fp:fp.write(raw)
            p.write_json(out/(stem+".receipt.json"),rec)
            require(p.read_bounded(path,MAX)==raw,"READBACK")
            try:result=profile(raw,ident)
            except (ValueError,KeyError,TypeError,ArithmeticError) as ex:
                result={"status":"SCHEMA_REVIEW","error_type":type(ex).__name__}
            reports.append({**rec,**result})
        except (ValueError,OSError,requests.RequestException) as ex:
            reports.append({**rec,"status":"TRANSPORT_OR_STORAGE_BLOCKED","error_type":type(ex).__name__})
            break
        print(ident[1],ident[2],reports[-1]["status"],flush=True)
    result={"status":"V108G_DETAIL_PROBE_COMPLETE" if len(reports)==len(PLAN) and
        all(x["status"]!="TRANSPORT_OR_STORAGE_BLOCKED" for x in reports) else "V108G_DETAIL_PROBE_REVIEW",
        "parent_report_sha256":PARENT_SHA,"economics_candidate_sha256":e.PIN,"planned_requests":len(PLAN),
        "http_request_attempts":len(reports),"results":reports,
        "distinct_response_hashes":len({x["response_sha256"] for x in reports if "response_sha256" in x}),
        "explicit_cash_candidates":sum(x["status"]=="EXPLICIT_CASH_FIELD_CANDIDATE" for x in reports),
        "date_verified_cash_candidates":sum(x["status"]=="EXPLICIT_CASH_FIELD_CANDIDATE" and x.get("response_date_verified") is True for x in reports),
        "historical_coverage_verified":False,"historical_announcement_vintage_verified":False,
        "approved_total_return_rows":0,"approved_training_rows":0,"production_neon_writes":0,"line_messages_sent":0,
        "trade_authorized":False,"model_release":"BLOCKED"}
    p.write_json(out/"report.json",result);return result

def main():
    ap=argparse.ArgumentParser(description=__doc__)
    for n in ("root","parent","ledger","output"):ap.add_argument("--"+n,type=Path,required=True)
    ap.add_argument("--retrieve",action="store_true",required=True);x=ap.parse_args()
    r=run(x.root,x.parent,x.ledger,x.output)
    print(json.dumps(r,ensure_ascii=False,indent=2,allow_nan=False));print(x.output/"report.json")

if __name__=="__main__":main()
