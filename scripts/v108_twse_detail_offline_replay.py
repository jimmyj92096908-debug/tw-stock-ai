"""Replay five frozen TWSE detail replies; allow exact observed lowercase success.

No network, no mutation of original receipts, no date or entitlement inference.
"""
import argparse
from collections import Counter
from datetime import datetime
from decimal import Decimal as D
import json
from pathlib import Path
from scripts import v108_twse_detail_probe as g

p=g.p
e=g.e
require=p.require
PARENT_SHA="6f924a7b605a22a61efe67c8f03626ea43b99c7b809c1def9c2de83f2dc8481d"
HASHES=("c007ac0bd3c26705c229daa35471c6044193e31fb4f334f072ced56951e0ef04",
        "a88a466a06ba6114b902b58c28fe498a949569ba1bf3ee148e1fc614f5e3a453",
        "0ad60330f267371f4698773be64dd9e8804a5031a29925853288399bc1e7ea8a",
        "8e0dd75df2112dbe0fe8086ef9b59be1ba970a9c40ee1923f33f152614210582",
        "8e0dd75df2112dbe0fe8086ef9b59be1ba970a9c40ee1923f33f152614210582")
SIZES=(489,486,480,483,483)
KNOWN_FIELDS=frozenset(("股票代號","證券代號","股票名稱","證券名稱","除權除息日期",
    "除權息日期","除權日期","除息日期",g.CASH,"無償配股率","每仟股無償配股",
    "現金增資配股率","現金增資認購價","現金股利","除權息前收盤價","除權息參考價"))

def parent_gate(folder):
    raw=p.read_bounded(folder/"report.json",p.MAX)
    require(p.sha(raw)==PARENT_SHA,"V108G_PARENT_SHA")
    r=e.d.c.decode(raw)
    require(r["status"]=="V108G_DETAIL_PROBE_COMPLETE" and r["parent_report_sha256"]==g.PARENT_SHA
        and r["economics_candidate_sha256"]==e.PIN and r["planned_requests"]==r["http_request_attempts"]==5
        and r["distinct_response_hashes"]==4 and r["explicit_cash_candidates"]==r["date_verified_cash_candidates"]==0
        and r["approved_training_rows"]==r["approved_total_return_rows"]==r["production_neon_writes"]==r["line_messages_sent"]==0
        and r["trade_authorized"] is False and r["model_release"]=="BLOCKED"
        and len(r["results"])==5,"PARENT_GATE")
    return r

def profile(raw,ident):
    obj=e.d.c.decode(raw);require(isinstance(obj,dict),"OBJECT")
    # The old profile is preserved verbatim for replay of original decisions.
    # Change only the in-memory status token passed to its existing checks.
    stat=obj.get("stat")
    base={"source_stat":stat,"identity":list(ident),"historical_available_at":None,
          "entitlement_verified":False,"model_admitted":False,"response_date_verified":False}
    if stat not in ("ok","OK"):return {**base,"status":"UNVERIFIED_STATUS"}
    derived=e.d.canon({**obj,"stat":"OK"})
    try:
        x=g.profile(derived,ident)
    except (ValueError,KeyError,TypeError,ArithmeticError) as exc:
        x={**base,"status":"SCHEMA_REVIEW","error_type":type(exc).__name__,
           "error_code":str(exc) if str(exc).isascii() and str(exc).replace("_","").isalpha() else "REVIEW_REQUIRED"}
    fields=obj.get("fields");rows=obj.get("data")
    result={**x,"source_stat":stat,"lowercase_status_accepted":stat=="ok",
        "top_level_keys":sorted(obj),"observed_fields":fields if isinstance(fields,list) else None,
        "source_row_count":len(rows) if isinstance(rows,list) else None}
    if isinstance(fields,list) and all(isinstance(k,str) for k in fields):
        headers=list(map(g.normalize,fields))
        if len(set(headers))==len(headers) and isinstance(rows,list) and len(rows)==1 and isinstance(rows[0],list) and len(rows[0])==len(headers):
            result["whitelisted_source_fields"]={k:v for k,v in zip(headers,rows[0])
                if k in KNOWN_FIELDS and isinstance(v,(str,int,float)) and not isinstance(v,bool)}
    return result

def cash_check(ident,record,source):
    # Independent range-table arithmetic is corroboration only, never a date proof.
    if record["status"]!="EXPLICIT_CASH_FIELD_CANDIDATE":return "NO_EXPLICIT_CASH"
    cash=e.number(record.get("cash_per_share_candidate"))
    prev=e.number(source.get("prior_close_candidate"))
    ref=e.number(source.get("reference_price_candidate"))
    if ident[3]!="CASH_DIVIDEND_CANDIDATE":return "NON_CASH_ONLY_EVENT"
    if None in (cash,prev,ref) or not 0<cash<prev or ref<=0:return "INCOMPLETE_OR_INVALID"
    residual=prev-ref-cash
    return "EXACT" if residual==0 else ("WITHIN_HALF_CENT" if abs(residual)<=D(".005") else "DIFFERS")

def run(root,parent,ledger):
    root,parent,ledger=map(lambda x:Path(x).absolute(),(root,parent,ledger))
    require(root==parent.parent==ledger.parent and not any(p._is_reparse(x) or not x.is_dir() or (x/".git").exists()
        for x in (root,parent,ledger,*root.parents)),"PRIVATE_SCOPE")
    r=parent_gate(parent)
    targets={tuple(x["identity"]):x for x in e.load(ledger)}
    results=[]
    for ident,h,n,rec in zip(g.PLAN,HASHES,SIZES,r["results"]):
        stem=ident[1]+"-"+ident[2]
        receipt=e.d.c.decode(p.read_bounded(parent/(stem+".receipt.json"),p.MAX))
        require(receipt=={k:rec[k] for k in ("identity","source","params","captured_at_utc","response_sha256","bytes")},"RECEIPT_PARITY")
        require(receipt["identity"]==list(ident) and receipt["source"]==g.URL and receipt["params"]==g.params(ident)
            and receipt["response_sha256"]==h and receipt["bytes"]==n,"REQUEST_PIN")
        require(datetime.fromisoformat(receipt["captured_at_utc"]).utcoffset().total_seconds()==0,"UTC")
        raw=p.read_bounded(parent/(stem+".raw.json"),g.MAX)
        require(len(raw)==n and p.sha(raw)==h,"RAW_HASH")
        require(rec=={**receipt,**g.profile(raw,ident)} and rec["source_stat"]=="ok"
            and rec["status"]=="UNVERIFIED_STATUS","ORIGINAL_PROFILE_PARITY")
        target=targets[ident]
        require(target["status"]=="DETAIL_POINTER_ONLY" and len(target["variants"])==1,"TARGET")
        src=target["variants"][0]["candidate"]
        require(src["detail_query_date_candidate"]==ident[2],"POINTER_PARITY")
        x=profile(raw,ident)
        results.append({**receipt,**x,"response_hash_shared_across_dates":HASHES.count(h)>1,
            "range_table_cash_only_arithmetic":cash_check(ident,x,src)})
        print(ident[1],ident[2],x["status"],flush=True)
    counts=Counter(x["status"] for x in results)
    require(sum(counts.values())==5,"COUNT")
    return {"status":"V108H_DETAIL_OFFLINE_REPLAY_COMPLETE","parent_report_sha256":PARENT_SHA,
        "economics_candidate_sha256":e.PIN,"raw_replies_reverified":5,"distinct_response_hashes":4,
        "status_counts":dict(counts),"results":results,
        "explicit_cash_candidates":counts["EXPLICIT_CASH_FIELD_CANDIDATE"],
        "date_verified_cash_candidates":sum(x["status"]=="EXPLICIT_CASH_FIELD_CANDIDATE" and x["response_date_verified"] for x in results),
        "original_receipts_unchanged":True,"request_date_not_response_date_proof":True,
        "historical_coverage_verified":False,"historical_announcement_vintage_verified":False,
        "approved_total_return_rows":0,"approved_training_rows":0,"http_requests":0,
        "production_neon_writes":0,"line_messages_sent":0,"trade_authorized":False,"model_release":"BLOCKED"}

def main():
    ap=argparse.ArgumentParser(description=__doc__)
    for n in ("root","parent","ledger","output"):ap.add_argument("--"+n,type=Path,required=True)
    x=ap.parse_args()
    require(x.output.absolute().parent==x.root.absolute() and x.output.suffix==".json"
        and not x.output.exists() and not x.output.is_symlink(),"OUTPUT_SCOPE")
    r=run(x.root,x.parent,x.ledger)
    p.write_json(x.output,r)
    print(json.dumps(r,ensure_ascii=False,indent=2,allow_nan=False));print(x.output)

if __name__=="__main__":main()
