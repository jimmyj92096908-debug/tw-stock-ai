"""Offline exact-field review of frozen action rows and annual reduction receipts."""
import argparse
from collections import Counter,defaultdict
from datetime import datetime
import json
from pathlib import Path
from scripts import v108_reduction_annual_probe as b

a=b.a
p=b.p
require=p.require
decode=a.h.g.e.prior.decode
PARENT_SHA="befefad8cadc239a4391b0f5f6dfaf7a9e418955f9ec2a5c499f8459f6a05228"
FIELDS=("恢復買賣日期","股票代號","名稱","停止買賣前收盤價格","恢復買賣參考價",
        "漲停價格","跌停價格","開盤競價基準","除權參考價","減資原因","詳細資料")
COUNTS=(31,26,15,16,16)
RAW_COUNTS=(31,26,15,17,17)

def parent_gate(folder):
    raw=p.read_bounded(folder/"report.json",p.MAX)
    require(p.sha(raw)==PARENT_SHA,"V108B_PARENT_SHA")
    r=decode(raw)
    require(r["status"]=="V108B_REDUCTION_ANNUAL_PROBE_COMPLETE"
        and r["parent_report_sha256"]==b.PARENT_SHA and r["frozen_event_sha256"]==a.a.FINAL_HASH
        and r["baseline_twse_reduction_identities"]==111 and r["baseline_gap_reference_sessions"]==401
        and r["http_request_attempts"]==r["planned_requests"]==r["annual_windows_reproducing_known"]==5
        and r["new_candidate_identities"]==r["known_not_reproduced"]==r["gap_sessions_certified"]==0
        and r["approved_training_rows"]==r["approved_total_return_rows"]==0
        and r["production_neon_writes"]==r["line_messages_sent"]==0
        and r["model_release"]=="BLOCKED" and len(r["results"])==5,"PARENT_GATE")
    return r

def value_kind(x):
    if x is None or isinstance(x,str) and x.strip() in ("","-","--"):return "MISSING"
    return "NUMERIC_TEXT" if a.cash.number(x) is not None else "OTHER"

class Inventory:
    def __init__(self,ids):
        self.ids=set(ids);self.seen=set();self.schemas=defaultdict(Counter)
        self.values=defaultdict(lambda:defaultdict(Counter));self.samples={}
        self.variants=defaultdict(set);self.outside=Counter()
    def add(self,ident,row):
        group=ident[0]+"/"+ident[3]
        if ident not in self.ids:self.outside[group]+=1;return
        self.seen.add(ident)
        keys=tuple(sorted(row));schema="|".join(keys)
        self.schemas[group][schema]+=1
        # These are source observations, not independent economic entitlements.
        for k in keys:self.values[group][k][value_kind(row[k])]+=1
        self.variants[ident].add(json.dumps(row,sort_keys=True,ensure_ascii=False,allow_nan=False))
        key=(group,schema)
        if key not in self.samples or ident<self.samples[key][0]:
            self.samples[key]=(ident,row)
    def result(self):
        return {"expected_identities":len(self.ids),"observed_identities":len(self.seen),
            "missing_identities":len(self.ids-self.seen),
            "raw_row_variant_identities":sum(len(v)>1 for v in self.variants.values()),
            "outside_frozen_union":dict(self.outside),
            "schemas":{g:dict(v) for g,v in sorted(self.schemas.items())},
            "field_observation_counts":{g:{k:dict(c) for k,c in sorted(v.items())} for g,v in sorted(self.values.items())},
            "schema_examples":[{"group":g,"fields":s.split("|"),"identity":i,"row":r}
                for (g,s),(i,r) in sorted(self.samples.items())]}

def annual_rows(raw,lo,hi,expected):
    obj=decode(raw)
    candidates=obj.get("tables",[obj])
    require(obj.get("stat")=="OK" and isinstance(candidates,list) and len(candidates)==1
        and isinstance(candidates[0],dict) and candidates[0].get("fields")==list(FIELDS),"ANNUAL_SCHEMA")
    rows=a.receipt.tables(obj,"reduction")
    admitted={};other=[]
    for row in rows:
        ident=a.receipt.event(row,"twse","reduction")
        if ident is None:
            other.append(row);continue
        ident=ident[0]
        require(lo.isoformat()<=ident[2]<=hi.isoformat() and ident in expected,"ANNUAL_SCOPE")
        require(ident not in admitted,"DUPLICATE_IDENTITY")
        admitted[ident]=row
    require(set(admitted)==expected,"ANNUAL_IDENTITY_PARITY")
    return admitted,other

def run(root,supplement,inventory,annual):
    root,inventory,annual=map(lambda x:Path(x).absolute(),(root,inventory,annual))
    require(root==inventory.parent==annual.parent and not any(p._is_reparse(x) or not x.is_dir()
        or (x/".git").exists() for x in (root,annual,*root.parents)),"PRIVATE_SCOPE")
    a_report=b.parent_gate(inventory);r=parent_gate(annual)
    cal,_=a.h.g.f.resolve_calendar(root,supplement)
    ids,records,_=a.replay(root,cal);gaps,months=a.gap_inventory(cal,records)
    require(gaps==a_report["gap_dates"] and months==a_report["gap_months"],"GAP_PARITY")
    old={x for x in ids if x[0]=="twse" and x[3]=="CAPITAL_REDUCTION"}
    require(len(old)==111,"BASELINE")
    observed={};outside=[];yearly=[];profile=Inventory(old)
    for (lo,hi),n,raw_n,rec in zip(b.PLAN,COUNTS,RAW_COUNTS,r["results"]):
        year=str(lo.year)
        receipt=decode(p.read_bounded(annual/(year+".receipt.json"),p.MAX))
        require(receipt=={k:rec[k] for k in ("year","source","start","end","params","captured_at_utc","response_sha256","bytes")},"RECEIPT_PARITY")
        require(receipt["year"]==lo.year and receipt["source"]==b.SOURCES["twse","reduction"]
            and receipt["start"]==lo.isoformat() and receipt["end"]==hi.isoformat()
            and receipt["params"]==b.parameters("twse",lo,hi),"REQUEST_PARITY")
        require(datetime.fromisoformat(receipt["captured_at_utc"]).utcoffset().total_seconds()==0,"UTC")
        raw=p.read_bounded(annual/(year+".raw.json"),b.MAX_BYTES)
        require(len(raw)==receipt["bytes"] and p.sha(raw)==receipt["response_sha256"],"RAW_HASH")
        check=b.profile(raw,lo,hi,old,{x["date"] for x in gaps})
        require(rec=={**receipt,"status":"PROFILED",**check},"PROFILE_PARITY")
        expected={x for x in old if lo.isoformat()<=x[2]<=hi.isoformat()}
        accepted,other=annual_rows(raw,lo,hi,expected)
        require(len(accepted)==n and len(accepted)+len(other)==raw_n,"ROW_COUNT")
        for ident,row in accepted.items():profile.add(ident,row)
        observed.update(accepted)
        outside.extend({"year":lo.year,"row":row} for row in other)
        yearly.append({"year":lo.year,"raw_rows":raw_n,"eligible_rows":n,"excluded_rows":len(other)})
    require(len(observed)==104 and len(old-set(observed))==7 and len(outside)==2,"ANNUAL_TOTAL")
    print("V108C ANNUAL RAW REPLAY PASS",flush=True)
    inv=Inventory(ids)
    _,diag=a.a.collect_expanded(root,ids,on_action_row=inv.add)
    require(inv.seen==ids and len(ids)==8223,"CALLBACK_CONSERVATION")
    return {"status":"V108C_ACTION_FIELD_SCHEMA_REVIEW_COMPLETE","parent_report_sha256":PARENT_SHA,
        "event_identity_sha256":a.a.FINAL_HASH,"annual_years_verified":5,"annual_raw_rows":106,
        "annual_eligible_identities":104,"annual_outside_candidate_rows":outside,
        "baseline_outside_annual_scope":sorted(old-set(observed)),"annual_field_review":profile.result(),
        "frozen_field_review":inv.result(),"cash_receipt_diagnostics":diag,
        "annual_yearly_counts":yearly,"gap_sessions_certified":0,
        "field_examples_not_entitlement":True,"detail_links_not_followed":True,
        "historical_coverage_verified":False,"historical_announcement_vintage_verified":False,
        "adjusted_prices_generated":0,"approved_total_return_rows":0,"approved_training_rows":0,
        "http_requests":0,"production_neon_writes":0,"line_messages_sent":0,
        "trade_authorized":False,"model_release":"BLOCKED"}

def main():
    ap=argparse.ArgumentParser(description=__doc__)
    for n in ("root","inventory","annual","output"):ap.add_argument("--"+n,type=Path,required=True)
    ap.add_argument("--supplement",type=Path)
    args=ap.parse_args()
    require(args.output.absolute().parent==args.root.absolute() and args.output.suffix==".json"
        and not args.output.exists() and not args.output.is_symlink(),"OUTPUT_SCOPE")
    r=run(args.root,args.supplement,args.inventory,args.annual)
    p.write_json(args.output,r)
    compact={k:v for k,v in r.items() if k not in ("frozen_field_review","annual_field_review")}
    for k in ("annual_field_review","frozen_field_review"):
        compact[k]={n:v for n,v in r[k].items() if n!="field_observation_counts"}
    print(json.dumps(compact,ensure_ascii=False,indent=2,allow_nan=False));print(args.output)

if __name__=="__main__":main()
