"""Offline TAIEX FMTQIK receipt replay and breadth/index comparison.

Local receipts corroborate source bytes, not historical publication vintages.
No TPEx substitution, trading instruction or trained model.
"""
import argparse
from collections import Counter
from decimal import Decimal as D
import json
from pathlib import Path
import re
from scripts import v109_breadth_regime_research as b
from scripts import v51_calendar_reference_audit as c

p=b.p
require=p.require
PARENT_SHA="53e6709e1f6d2564f130488e66926a99d86ad2aff7667eaa477208140d77f649"
MAX=24*1024**2
FIELD="發行量加權股價指數"
AMOUNT="成交金額"

def gate(path):
    raw=p.read_bounded(path,MAX);require(p.sha(raw)==PARENT_SHA,"V109B_PARENT_SHA")
    r=b.a.e.d.c.decode(raw)
    require(r["status"]=="V109B_BREADTH_REGIME_RESEARCH_COMPLETE" and r["parent_report_sha256"]==b.PARENT_SHA
        and r["snapshot_sha256"]==b.a.e.SNAPSHOT_HASH and r["calendar_sha256"]==b.a.e.d.a.h.g.f.EXPECTED_HASH
        and r["reference_sessions"]==1216 and r["market_session_rows"]==2432 and len(r["rows"])==2432
        and r["thresholds_not_optimized"] is True and r["action_mask_not_point_in_time"] is True
        and r["approved_training_rows"]==r["approved_total_return_rows"]==r["model_fit_runs"]==r["http_requests"]==0
        and r["production_neon_writes"]==r["line_messages_sent"]==0 and r["model_release"]=="BLOCKED","PARENT_GATE")
    return r

def numeric(x):
    require(isinstance(x,str) and re.fullmatch(r"(?:[0-9]{1,16}|[0-9]{1,3}(?:,[0-9]{3}){1,5})(?:\.[0-9]{1,6})?",x.strip()) is not None,"INDEX_NUMBER")
    return D(x.strip().replace(",",""))

def parse(raw,receipt,month):
    days=c.parse_month(raw,receipt,month)
    obj=b.a.e.d.c.decode(raw)
    f=obj["fields"]
    require(all(isinstance(k,str) for k in f) and len(set(f))==len(f) and FIELD in f and AMOUNT in f,"INDEX_SCHEMA")
    result={}
    for row in obj["data"]:
        x=dict(zip(f,row));day=c.date_value(x["日期"]).isoformat()
        price=numeric(x[FIELD]);amount=numeric(x[AMOUNT])
        require(price>0 and amount>=0 and amount==amount.to_integral_value(),"INDEX_VALUE")
        result[day]=(price,amount)
    require(set(result)=={x.isoformat() for x in days},"DATE_PARITY")
    return result

def merge(old,new):
    if old is None:return new
    if new is None:return old
    require(set(old)<=set(new),"SUPPLEMENT_LOSES_DATES")
    require(all(new[k]==v for k,v in old.items()),"INDEX_REVISION_REVIEW")
    return new

def load_index(root,supplement,cal):
    base=root/"official-market-calendar-cache"
    require(all(x.is_dir() and not p._is_reparse(x) for x in (base,supplement)),"INDEX_DIRECTORY")
    result={};manifest=[]
    for month in c.months():
        pair=[]
        for folder in (base,supplement):
            raw_path=folder/f"twse-fmtqik-{month}.response.json"
            rec_path=folder/f"twse-fmtqik-{month}.receipt.json"
            if not raw_path.exists() and not rec_path.exists():
                pair.append(None);continue
            raw=c.read_file(raw_path);rec_raw=c.read_file(rec_path)
            rec=b.a.e.d.c.decode(rec_raw)
            pair.append(parse(raw,rec,month))
            manifest.append({"month":month,"directory":folder.name,"raw_sha256":p.sha(raw),"receipt_sha256":p.sha(rec_raw),"rows":len(pair[-1])})
        chosen=merge(*pair);require(chosen is not None,"MISSING_MONTH")
        for day,val in chosen.items():
            if day in cal:
                require(day not in result,"DUPLICATE_INDEX_DATE");result[day]=val
    require(sorted(result)==list(cal),"INDEX_CALENDAR_PARITY")
    return result,manifest

def metrics(history):
    close,amount=history[-1]
    values={}
    for w in (20,60,120):
        if len(history)<w+1:
            values[str(w)]=None;continue
        avg=sum(z[0] for z in history[-w:])/w
        prev=history[-w-1][0]
        values[str(w)]={"ma":format(avg,"f"),"above_ma":close>avg,
            "below_ma":close<avg,"return_percent":round(float(100*(close/prev-1)),6)}
    a20=sum(z[1] for z in history[-21:-1])/20 if len(history)>=21 else None
    return {"close":format(close,"f"),"turnover_twd":format(amount,"f"),"windows":values,
        "turnover_ratio_prior20":round(float(amount/a20),6) if a20 is not None and a20>0 else None}

def state(m):
    x,y=(m["windows"][str(w)] for w in (20,60))
    if x is None or y is None:return "INSUFFICIENT"
    if x["above_ma"] and y["above_ma"]:return "INDEX_ABOVE_BOTH"
    if x["below_ma"] and y["below_ma"]:return "INDEX_BELOW_BOTH"
    return "INDEX_MIXED"

def compare(index_state,breadth_state):
    if "INSUFFICIENT" in (index_state,breadth_state):return "INSUFFICIENT"
    if index_state=="INDEX_ABOVE_BOTH" and breadth_state=="BROAD_STRENGTH":return "ALIGNED_STRENGTH"
    if index_state=="INDEX_BELOW_BOTH" and breadth_state=="BROAD_WEAKNESS":return "ALIGNED_WEAKNESS"
    if index_state=="INDEX_ABOVE_BOTH" and breadth_state=="BROAD_WEAKNESS":return "INDEX_STRONG_BREADTH_WEAK"
    if index_state=="INDEX_BELOW_BOTH" and breadth_state=="BROAD_STRENGTH":return "INDEX_WEAK_BREADTH_STRONG"
    return "MIXED"

def integrate(cal,index,rows):
    require(len(rows)==len(cal) and [x["date"] for x in rows]==list(cal) and all(x["market"]=="twse" for x in rows),"BREADTH_SESSION_PARITY")
    result=[];history=[]
    for day,row in zip(cal,rows):
        history.append(index[day]);m=metrics(history);s=state(m)
        variants={}
        for v in b.VARIANTS:
            breadth=row["variants"][v]["state"]
            require(breadth in ("INSUFFICIENT","BROAD_STRENGTH","BROAD_WEAKNESS","MIXED") and row["variants"][v]["model_admitted"] is False,"BREADTH_STATE")
            variants[v]={"breadth_state":breadth,"comparison":compare(s,breadth)}
        result.append({"market":"twse","date":day,"index_code":"TAIEX","index_basis":"price_return",
            "index_metrics":m,"index_state":s,"variants":variants,"historical_available_at":None,"model_admitted":False})
    return result

def run(root,parent,supplement):
    root,parent,supplement=map(lambda x:Path(x).absolute(),(root,parent,supplement))
    require(root==parent.parent==supplement.parent and not any(p._is_reparse(x) or not x.is_dir() or (x/".git").exists()
        for x in (root,supplement,*root.parents)),"PRIVATE_SCOPE")
    r=gate(parent);cal,src=b.a.e.d.a.h.g.f.resolve_calendar(root,supplement)
    require([(x["market"],x["date"]) for x in r["rows"]]==[(m,d) for m in b.MARKETS for d in cal],"PARENT_SESSION_PARITY")
    index,manifest=load_index(root,supplement,cal)
    result=integrate(cal,index,[x for x in r["rows"] if x["market"]=="twse"])
    require(len(result)==1216 and len(list(c.months()))==61,"COUNT")
    return {"status":"V109C_TAIEX_BREADTH_RESEARCH_COMPLETE","parent_report_sha256":PARENT_SHA,
        "calendar_sha256":r["calendar_sha256"],"snapshot_sha256":r["snapshot_sha256"],
        "calendar_supplement_directory":src,"reference_sessions":1216,"taiex_sessions":len(result),
        "tpex_index_sessions":0,"source_months":61,"local_source_receipts":len(manifest),"manifest":manifest,
        "index_state_counts":dict(Counter(x["index_state"] for x in result)),
        "comparison_counts":{v:dict(Counter(x["variants"][v]["comparison"] for x in result)) for v in b.VARIANTS},
        "source":"TWSE FMTQIK local receipt replay","source_receipt_match_not_independent_authentication":True,
        "official_index_independent_crosscheck":False,"tpex_index_not_substituted":True,
        "historical_availability_verified":False,"historical_roster_verified":False,"corporate_actions_verified":False,
        "price_index_not_total_return":True,"thresholds_not_optimized":True,"approved_training_rows":0,
        "approved_total_return_rows":0,"model_fit_runs":0,"http_requests":0,"production_neon_writes":0,
        "line_messages_sent":0,"trade_authorized":False,"model_release":"BLOCKED","rows":result}

def main():
    ap=argparse.ArgumentParser(description=__doc__)
    for n in ("root","parent","supplement","output"):ap.add_argument("--"+n,type=Path,required=True)
    x=ap.parse_args()
    require(x.output.absolute().parent==x.root.absolute() and x.output.suffix==".json"
        and not x.output.exists() and not x.output.is_symlink(),"OUTPUT_SCOPE")
    r=run(x.root,x.parent,x.supplement)
    p.write_json(x.output,r)
    print(json.dumps({**r,"manifest":len(r["manifest"]),"rows":r["rows"][-1:]},ensure_ascii=False,indent=2,allow_nan=False))
    print(x.output)
if __name__=="__main__":main()
