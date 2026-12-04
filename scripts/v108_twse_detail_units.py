"""Unit-aware offline review of pinned TWSE detail evidence, not entitlement."""
import argparse
from collections import Counter
from decimal import Decimal as D
import json
from pathlib import Path
import re
from scripts import v108_twse_detail_offline_replay as h

g=h.g
e=h.e
p=h.p
require=p.require
PARENT_SHA="83aa1982f7498bbc6b0072682f06f501de741e39654eac04d6a9e19e96591725"
FIELDS=("股票代號","股票名稱",g.CASH,"(增資配股)除權",
        "A.按普通股股東持股比例每千股無償配股","B.員工紅利轉增資",
        "C.(有償)現金增資","每股認購金額","a.公開承銷","b.員工認購",
        "c.原股東認購","按股東持股比例每千股認購")
# Units are field-specific. Unknown units and missing values never become zero.
UNITS={g.CASH:("元/股",),FIELDS[3]:("股",),FIELDS[4]:("股","股/千股","股/仟股"),
       FIELDS[5]:("股",),FIELDS[6]:("股",),FIELDS[7]:("元/股","元"),
       FIELDS[8]:("股",),FIELDS[9]:("股",),FIELDS[10]:("股",),
       FIELDS[11]:("股","股/千股","股/仟股")}

def parse_amount(raw,units):
    if not isinstance(raw,str):return None
    raw=raw.strip().replace("／","/")
    m=re.fullmatch(r"([0-9]{1,16}(?:\.[0-9]{1,16})?)[ \u00a0\u3000]*(.+)",raw)
    if m is None or m.group(2) not in units:return None
    return e.number(m.group(1))

def candidate(raw,ident,source):
    obj=e.d.c.decode(raw)
    require(isinstance(obj,dict) and set(obj)=={"stat","fields","data"} and obj["stat"]=="ok","DETAIL_OBJECT")
    require(isinstance(obj["fields"],list) and tuple(map(g.normalize,obj["fields"]))==FIELDS,"DETAIL_FIELDS")
    rows=obj["data"];require(isinstance(rows,list) and len(rows)==1 and isinstance(rows[0],list)
        and len(rows[0])==len(FIELDS) and all(isinstance(v,str) for v in rows[0]),"DETAIL_ROW")
    row=dict(zip(FIELDS,rows[0]))
    require(row[FIELDS[0]].strip()==ident[1] and bool(row[FIELDS[1]].strip()),"ISSUER")
    values={k:parse_amount(row[k],units) for k,units in UNITS.items()}
    cash=values[g.CASH];bonus=values[FIELDS[4]]
    status="EXPLICIT_CASH_UNIT_CANDIDATE" if cash is not None else "CASH_UNIT_REVIEW"
    # Only the explicitly defined ordinary-share bonus field controls share ratio.
    # Other rights, employee capital and subscription amounts must be known zero.
    zero_fields=tuple(FIELDS[i] for i in (5,6,7,8,9,10,11))
    no_other=all(values[k] is not None and values[k]==0 for k in zero_fields)
    simple=False
    if cash is not None and bonus is not None and no_other:
        kind=ident[3]
        simple=(kind=="CASH_DIVIDEND_CANDIDATE" and cash>0 and bonus==0 or
                kind=="RIGHTS_CANDIDATE" and cash==0 and bonus>0 or
                kind=="MIXED_OR_UNKNOWN" and cash>0 and bonus>0)
    prev=e.number(source.get("prior_close_candidate"))
    ref=e.number(source.get("reference_price_candidate"))
    cash_arithmetic=h.cash_check(ident,{"status":"EXPLICIT_CASH_FIELD_CANDIDATE" if cash is not None else "UNKNOWN",
        "cash_per_share_candidate":None if cash is None else format(cash,"f")},source)
    residual=None
    if simple and prev is not None and ref is not None and prev>cash and ref>0:
        mult=1+bonus/1000
        residual=mult*ref+cash-prev
        arithmetic="EXACT" if residual==0 else ("WITHIN_HALF_CENT" if abs(residual)<=mult*D(".005") else "DIFFERS")
    else:arithmetic="NOT_EVALUATED"
    return {"identity":list(ident),"status":status,
        "raw_economic_fields":{k:row[k] for k in FIELDS[2:]},
        "unit_parsed_amounts":{k:None if v is None else format(v,"f") for k,v in values.items()},
        "cash_per_share_candidate":None if cash is None else format(cash,"f"),
        "bonus_shares_per_1000_candidate":None if bonus is None else format(bonus,"f"),
        "other_amounts_explicitly_zero":no_other,"simple_economics_candidate":simple,
        "cash_only_reference_arithmetic":cash_arithmetic,"simple_reference_arithmetic":arithmetic,
        "simple_reference_residual":None if residual is None else format(residual,"f"),
        "response_date_verified":False,"historical_available_at":None,
        "entitlement_verified":False,"model_admitted":False}

def parent_gate(path):
    raw=p.read_bounded(path,p.MAX);require(p.sha(raw)==PARENT_SHA,"V108H_PARENT_SHA")
    r=e.d.c.decode(raw)
    require(r["status"]=="V108H_DETAIL_OFFLINE_REPLAY_COMPLETE" and r["parent_report_sha256"]==h.PARENT_SHA
        and r["economics_candidate_sha256"]==e.PIN and r["raw_replies_reverified"]==5
        and r["distinct_response_hashes"]==4 and r["status_counts"]=={"AMOUNT_SCHEMA_REVIEW":5}
        and r["explicit_cash_candidates"]==r["date_verified_cash_candidates"]==0
        and r["original_receipts_unchanged"] is True
        and r["approved_training_rows"]==r["approved_total_return_rows"]==r["http_requests"]==r["production_neon_writes"]==r["line_messages_sent"]==0
        and r["model_release"]=="BLOCKED" and len(r["results"])==5,"PARENT_GATE")
    return r

def run(root,parent,detail,ledger):
    root,parent,detail,ledger=map(lambda x:Path(x).absolute(),(root,parent,detail,ledger))
    require(root==parent.parent==detail.parent==ledger.parent and not any(
        p._is_reparse(x) or not x.is_dir() or (x/".git").exists() for x in (root,detail,ledger,*root.parents)),"PRIVATE_SCOPE")
    r=parent_gate(parent)
    require(h.run(root,detail,ledger)==r,"V108H_REPLAY_PARITY")
    targets={tuple(x["identity"]):x["variants"][0]["candidate"] for x in e.load(ledger)}
    results=[]
    for ident,sha,n,old in zip(g.PLAN,h.HASHES,h.SIZES,r["results"]):
        stem=ident[1]+"-"+ident[2]
        raw=p.read_bounded(detail/(stem+".raw.json"),g.MAX)
        require(len(raw)==n and p.sha(raw)==sha,"RAW_HASH")
        x=candidate(raw,ident,targets[ident])
        require(x["raw_economic_fields"][g.CASH]==old["whitelisted_source_fields"][g.CASH],"CASH_RAW_PARITY")
        x["response_sha256"]=sha
        x["response_hash_shared_across_dates"]=h.HASHES.count(sha)>1
        results.append(x)
        print(ident[1],ident[2],x["status"],x["cash_per_share_candidate"],flush=True)
    counts=Counter(x["status"] for x in results)
    require(sum(counts.values())==5,"COUNT")
    return {"status":"V108I_DETAIL_UNIT_REVIEW_COMPLETE","parent_report_sha256":PARENT_SHA,
        "economics_candidate_sha256":e.PIN,"raw_replies_reverified":5,
        "explicit_cash_unit_candidates":counts["EXPLICIT_CASH_UNIT_CANDIDATE"],
        "simple_economics_candidates":sum(x["simple_economics_candidate"] for x in results),
        "date_verified_candidates":0,"results":results,
        "original_receipts_unchanged":True,"request_date_not_response_date_proof":True,
        "reference_arithmetic_not_entitlement":True,"historical_coverage_verified":False,
        "historical_announcement_vintage_verified":False,"approved_total_return_rows":0,
        "approved_training_rows":0,"http_requests":0,"production_neon_writes":0,
        "line_messages_sent":0,"trade_authorized":False,"model_release":"BLOCKED"}

def main():
    ap=argparse.ArgumentParser(description=__doc__)
    for n in ("root","parent","detail","ledger","output"):ap.add_argument("--"+n,type=Path,required=True)
    x=ap.parse_args()
    require(x.output.absolute().parent==x.root.absolute() and x.output.suffix==".json"
        and not x.output.exists() and not x.output.is_symlink(),"OUTPUT_SCOPE")
    r=run(x.root,x.parent,x.detail,x.ledger)
    p.write_json(x.output,r)
    print(json.dumps(r,ensure_ascii=False,indent=2,allow_nan=False));print(x.output)

if __name__=="__main__":main()
