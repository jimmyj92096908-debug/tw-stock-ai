"""Bounded TWSE dividend preview range probe; never assume historical availability."""
import argparse
from collections import Counter,defaultdict
from datetime import date,datetime,timezone
from pathlib import Path
import json
import shutil
import time
import requests
from scripts import v108_price_basis_witness as e

p=e.p
require=p.require
URL="https://www.twse.com.tw/rwd/zh/exRight/TWT48U"
PARENT_SHA="1d0e747f7bb9ccf380fc87dac56774b96365c51e856cbd4178bd870f3b7f8e05"
PLAN=(("2022-07-01","2022-07-31"),("2023-07-01","2023-07-31"),
      ("2026-07-01","2026-07-31"),("2026-12-01","2026-12-31"))
FIELDS=("除權除息日期","股票代號","除權息","無償配股率","現金增資配股率","現金增資認購價","現金股利")
MAX=4*1024**2

def params(lo,hi):
    return {"startDate":lo.replace("-",""),"endDate":hi.replace("-",""),"response":"json"}

def fetch(lo,hi):
    with requests.get(URL,params=params(lo,hi),headers={"Accept":"application/json","User-Agent":"TwStockResearch/1.0"},
                      timeout=(10,35),stream=True,allow_redirects=False) as r:
        require(r.status_code==200,"HTTP_STATUS")
        data=bytearray()
        for chunk in r.iter_content(65536):
            data.extend(chunk);require(len(data)<=MAX,"RESPONSE_CAP")
    return bytes(data)

def gate(path):
    raw=p.read_bounded(path,p.MAX)
    require(p.sha(raw)==PARENT_SHA,"V108E_PARENT_SHA")
    r=e.d.c.decode(raw)
    require(r["status"]=="V108E_RETROSPECTIVE_PRICE_BASIS_WITNESSES_COMPLETE"
        and r["parent_report_sha256"]==e.PARENT_SHA and r["economics_candidate_sha256"]==e.PIN
        and r["snapshot_sha256"]==e.SNAPSHOT_HASH and r["authenticated_price_rows"]==1778742
        and r["snapshot_stock_series"]==1533 and r["simple_candidates"]==3265
        and r["approved_total_return_rows"]==r["approved_training_rows"]==r["adjusted_prices_generated"]==0
        and r["http_requests"]==r["production_neon_writes"]==r["line_messages_sent"]==0
        and r["model_release"]=="BLOCKED","V108E_PARENT_GATE")

def inspect(raw,lo,hi,targets):
    obj=e.d.c.decode(raw)
    require(isinstance(obj,dict),"OBJECT")
    result={"source_stat":obj.get("stat"),"target_count":len(targets),"matched_identities":0,
            "outside_window_rows":0,"source_rows":0,"eligible_rows":0,"candidate_rows":[],
            "historical_availability_verified":False}
    if obj.get("stat")!="OK":
        return {**result,"status":"UNVERIFIED_STATUS"}
    tables=obj.get("tables",[obj])
    require(isinstance(tables,list) and len(tables)==1 and isinstance(tables[0],dict),"TABLE")
    t=tables[0];fields=t.get("fields");rows=t.get("data")
    require(isinstance(fields,list) and all(isinstance(x,str) for x in fields)
        and len(set(fields))==len(fields) and set(FIELDS)<=set(fields)
        and isinstance(rows,list) and len(rows)<=8000,"SCHEMA")
    result["fields"]=fields;result["source_rows"]=len(rows)
    seen=defaultdict(set);outside=0;eligible=0
    for row in rows:
        require(isinstance(row,list) and len(row)==len(fields),"ROW_WIDTH")
        x=dict(zip(fields,row));s=str(x["股票代號"]).strip()
        day=e.d.a.receipt._parse_official_event_date(x["除權除息日期"],market="twse",kind="ex",symbol=s).isoformat()
        if not lo<=day<=hi:outside+=1;continue
        if not e.d.a.h.g.e.eligible(s):continue
        eligible+=1
        k={"息":"CASH_DIVIDEND_CANDIDATE","權":"RIGHTS_CANDIDATE","權息":"MIXED_OR_UNKNOWN"}.get(x["除權息"])
        if k is None:continue
        ident=("twse",s,day,k)
        if ident not in targets:continue
        vals=tuple(e.number(str(x[f])) for f in FIELDS[3:])
        seen[ident].add(tuple(None if v is None else format(v,"f") for v in vals))
    result.update({"outside_window_rows":outside,"eligible_rows":eligible})
    if outside:return {**result,"status":"OUTSIDE_WINDOW_REVIEW"}
    for ident,variants in sorted(seen.items()):
        # Keep only explicit values; never copy latest financial columns.
        result["candidate_rows"].append({"identity":ident,
            "status":"EXPLICIT_NUMERIC_CANDIDATE" if len(variants)==1 and None not in next(iter(variants)) else "AMOUNT_REVIEW",
            "variants":[dict(zip(FIELDS[3:],v)) for v in sorted(variants,key=str)],
            "historical_available_at":None,"entitlement_verified":False,"model_admitted":False})
    result["matched_identities"]=len(seen)
    return {**result,"status":"IN_WINDOW_PROFILED" if rows else "EMPTY_UNVERIFIED"}

def run(root,parent,ledger,out,*,fetcher=fetch,pause=time.sleep):
    root,parent,ledger,out=map(lambda x:Path(x).absolute(),(root,parent,ledger,out))
    require(parent.parent==ledger.parent==out.parent==root and not out.exists()
        and not out.is_symlink() and out.name.startswith("v108f-preview-")
        and not any(p._is_reparse(x) or not x.is_dir() or (x/".git").exists() for x in (root,ledger,*root.parents)),"PRIVATE_SCOPE")
    gate(parent);rows=e.load(ledger)
    all_targets={tuple(x["identity"]) for x in rows if x["identity"][0]=="twse" and x["identity"][3]!="CAPITAL_REDUCTION"}
    require(len(all_targets)==4586,"TARGET_COUNT")
    require(shutil.disk_usage(root).free>=1024**3,"FREE_DISK")
    out.mkdir(exist_ok=False);reports=[]
    for lo,hi in PLAN:
        if reports:pause(5)
        targets={x for x in all_targets if lo<=x[2]<=hi}
        rec={"start":lo,"end":hi,"source":URL,"params":params(lo,hi),"target_count":len(targets)}
        try:
            raw=fetcher(lo,hi);require(isinstance(raw,bytes) and 0<len(raw)<=MAX,"RESPONSE_CAP")
            rec.update({"captured_at_utc":datetime.now(timezone.utc).isoformat(),"response_sha256":p.sha(raw),"bytes":len(raw)})
            stem=lo[:7];path=out/(stem+".raw.json")
            with path.open("xb") as f:f.write(raw)
            p.write_json(out/(stem+".receipt.json"),rec)
            require(p.read_bounded(path,MAX)==raw,"READBACK")
            try:profile=inspect(raw,lo,hi,targets)
            except (ValueError,KeyError,TypeError,ArithmeticError) as ex:
                profile={"status":"SCHEMA_REVIEW","error_type":type(ex).__name__}
            reports.append({**rec,**profile})
        except (ValueError,OSError,requests.RequestException) as ex:
            reports.append({**rec,"status":"TRANSPORT_OR_STORAGE_BLOCKED","error_type":type(ex).__name__})
            break
        print(lo[:7],reports[-1]["status"],reports[-1].get("matched_identities",0),flush=True)
    r={"status":"V108F_TWSE_PREVIEW_PROBE_COMPLETE" if len(reports)==4 and reports[-1]["status"]!="TRANSPORT_OR_STORAGE_BLOCKED" else "V108F_PREVIEW_PROBE_REVIEW",
        "parent_report_sha256":PARENT_SHA,"economics_candidate_sha256":e.PIN,"planned_requests":4,
        "http_request_attempts":len(reports),"total_twse_ex_targets":len(all_targets),
        "matched_candidate_identities":sum(x.get("matched_identities",0) for x in reports),
        "numeric_candidate_identities":sum(y["status"]=="EXPLICIT_NUMERIC_CANDIDATE" for x in reports for y in x.get("candidate_rows",[])),
        "results":reports,"historical_coverage_verified":False,"historical_announcement_vintage_verified":False,
        "latest_financial_values_not_emitted":True,"approved_total_return_rows":0,"approved_training_rows":0,
        "production_neon_writes":0,"line_messages_sent":0,"trade_authorized":False,"model_release":"BLOCKED"}
    p.write_json(out/"report.json",r)
    return r

def main():
    ap=argparse.ArgumentParser(description=__doc__)
    for n in ("root","parent","ledger","output"):ap.add_argument("--"+n,type=Path,required=True)
    ap.add_argument("--retrieve",action="store_true",required=True);x=ap.parse_args()
    r=run(x.root,x.parent,x.ledger,x.output)
    print(json.dumps({**r,"results":[{k:v for k,v in x.items() if k!="candidate_rows"} for x in r["results"]]},ensure_ascii=False,indent=2,allow_nan=False))
    print(x.output/"report.json")
if __name__=="__main__":main()
