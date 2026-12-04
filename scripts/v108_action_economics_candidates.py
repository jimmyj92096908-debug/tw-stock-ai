"""Offline economic candidates from frozen public action rows, not entitlements."""
import argparse
from collections import Counter,defaultdict
from datetime import date
from decimal import Decimal as D
from html.parser import HTMLParser
import hashlib
import json
from pathlib import Path
import re
import shutil
from scripts import v108_action_field_schema_review as c

a=c.a
p=c.p
require=p.require
PARENT_SHA="6983660607bb5fdb0797f9b44afd6dd2b2ff08b4bc415edf13069388257ba818"
LEAK_FIELDS=("最近一次申報資料季別/日期","最近一次申報每股(單位)淨值","最近一次申報每股(單位)盈餘")
DETAIL_KEYS=("股票代號/股票名稱","停止買賣日期","恢復買賣日期","每壹仟股換發新股票","每股退還股款",
             "現金增資總股數","現金增資認購價","現金增資配股率")
EX_FIELDS=("現金股利","每仟股無償配股","現金增資股數","現金增資認購價",
           "公開承銷股數","員工認購股數","原股東認購股數","按持股比例仟股認購")
MAX_OUTPUT=32*1024**2

def canon(x):
    return json.dumps(x,ensure_ascii=False,sort_keys=True,separators=(",",":"),allow_nan=False).encode()
def digest(x):return p.sha(canon(x))

class Detail(HTMLParser):
    """Exact observed table structure; unexpected markup is quarantined."""
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.stack=[];self.rows=[];self.cells=[];self.buf=[];self.finished=False
    def handle_starttag(self,tag,attrs):
        require(not attrs and not self.finished,"DETAIL_MARKUP")
        expected={():("table",),("table",):("tr",),("table","tr"):("th",) if not self.cells else ("td",) if len(self.cells)==1 else ()}
        require(tag in expected.get(tuple(self.stack),()),"DETAIL_MARKUP")
        if tag=="tr":self.cells=[]
        if tag in ("th","td"):self.buf=[]
        self.stack.append(tag)
    def handle_endtag(self,tag):
        require(bool(self.stack) and self.stack[-1]==tag,"DETAIL_MARKUP")
        self.stack.pop()
        if tag in ("th","td"):self.cells.append("".join(self.buf).strip())
        if tag=="tr":
            require(len(self.cells)==2,"DETAIL_CELLS")
            self.rows.append(tuple(self.cells));self.cells=[]
        if tag=="table":self.finished=True
    def handle_data(self,data):
        if self.stack and self.stack[-1] in ("th","td"):self.buf.append(data)
        else:require(not data.strip(),"DETAIL_TEXT")
    def handle_comment(self,data):raise ValueError("DETAIL_MARKUP")
    def handle_decl(self,data):raise ValueError("DETAIL_MARKUP")
    def handle_pi(self,data):raise ValueError("DETAIL_MARKUP")
    def handle_startendtag(self,tag,attrs):raise ValueError("DETAIL_MARKUP")

def detail(raw):
    require(isinstance(raw,str) and 0<len(raw)<=16000,"DETAIL_LENGTH")
    parser=Detail();parser.feed(raw);parser.close()
    require(parser.finished and not parser.stack and len(parser.rows)==len(DETAIL_KEYS),"DETAIL_STRUCTURE")
    keys=[k.removesuffix(":") for k,_ in parser.rows]
    require(tuple(keys)==DETAIL_KEYS,"DETAIL_FIELDS")
    return dict(zip(keys,(v for _,v in parser.rows)))

def roc(x):
    require(isinstance(x,str) and bool(re.fullmatch(r"[0-9]{3}/[0-9]{2}/[0-9]{2}",x)),"DETAIL_DATE")
    y,m,d=map(int,x.split("/"))
    return date(y+1911,m,d).isoformat()

def amount(x,unit):
    require(isinstance(x,str),"DETAIL_AMOUNT")
    m=re.fullmatch(r"([0-9]{1,12}(?:\.[0-9]{1,8})?)\s*"+re.escape(unit),x)
    require(m is not None,"DETAIL_AMOUNT")
    v=a.cash.number(m.group(1));require(v is not None,"DETAIL_AMOUNT")
    return v

def numeric(row,k):
    n=a.cash.number(row.get(k))
    return None if n is None else format(n,"f")

def base(row,prev,ref):
    return {"prior_close_candidate":numeric(row,prev),"reference_price_candidate":numeric(row,ref)}

def pointer(raw,sid,day,kind):
    require(isinstance(raw,str),"DETAIL_POINTER")
    m=re.fullmatch(r"([1-9][0-9]{3}) *,([0-9]{8})",raw)
    require(m is not None and m.group(1)==sid,"DETAIL_POINTER")
    d=date.fromisoformat(m.group(2)[:4]+"-"+m.group(2)[4:6]+"-"+m.group(2)[6:]).isoformat()
    require(d==day if kind!="CAPITAL_REDUCTION" else d<day,"DETAIL_POINTER_DATE")
    return d

def candidate(ident,row):
    m,s,d,k=ident
    if m=="twse":
        reduction=k=="CAPITAL_REDUCTION"
        out=base(row,"停止買賣前收盤價格" if reduction else "除權息前收盤價",
                 "恢復買賣參考價" if reduction else "除權息參考價")
        out.update({"status":"DETAIL_POINTER_ONLY","detail_query_date_candidate":pointer(row.get("詳細資料"),s,d,k),
                    "cash_per_old_share":None,"share_multiplier_candidate":None})
        if reduction:out["reduction_reason"]=row.get("減資原因")
        else:out["combined_rights_dividend_value_not_cash"]=numeric(row,"權值+息值")
        return out
    if k=="CAPITAL_REDUCTION":
        out=base(row,"最後交易日之收盤價格","減資恢復買賣開始日參考價格")
        v=detail(row.get("詳細資料"))
        require(re.fullmatch(re.escape(s)+r"\s*/\s*.+",v[DETAIL_KEYS[0]]) is not None,"DETAIL_ISSUER")
        stop,resume=roc(v[DETAIL_KEYS[1]]),roc(v[DETAIL_KEYS[2]])
        require(stop<resume==d,"DETAIL_DATE_PARITY")
        shares=amount(v[DETAIL_KEYS[3]],"股");cash=amount(v[DETAIL_KEYS[4]],"元/股")
        require(0<shares<=1000,"EXCHANGE_RATIO")
        reason=row.get("減資原因")
        no_rights=all(v[key]=="NA" for key in DETAIL_KEYS[5:])
        simple=no_rights and ((reason=="彌補虧損" and cash==0) or (reason=="退還股款" and cash>0))
        ratio=shares/1000
        prev,ref=out["prior_close_candidate"],out["reference_price_candidate"]
        residual=ratio*D(ref)+cash-D(prev) if simple and prev is not None and ref is not None and min(D(prev),D(ref))>0 else None
        out.update({"status":"SIMPLE_REDUCTION_CANDIDATE" if simple else "COMPLEX_REDUCTION_REVIEW",
                    "stop_date_candidate":stop,"resume_date_candidate":resume,"reduction_reason":reason,
                    "shares_per_1000_old":format(shares,"f"),"cash_per_old_share":format(cash,"f"),
                    "share_multiplier_candidate":format(ratio,"f"),"subscription_detail_fields":{key:v[key] for key in DETAIL_KEYS[5:]},
                    "reference_value_residual_per_old_share":None if residual is None else format(residual,"f")})
        return out
    out=base(row,"除權息前收盤價","除權息參考價")
    values={k:numeric(row,k) for k in EX_FIELDS}
    cash,bonus=values[EX_FIELDS[0]],values[EX_FIELDS[1]]
    simple=all(v is not None for v in values.values()) and all(D(values[k])==0 for k in EX_FIELDS[2:])
    ratio=1+D(bonus)/1000 if bonus is not None else None
    prev,ref=out["prior_close_candidate"],out["reference_price_candidate"]
    residual=ratio*D(ref)+D(cash)-D(prev) if simple and prev is not None and ref is not None and min(D(prev),D(ref))>0 else None
    out.update({"status":"SIMPLE_EX_CANDIDATE" if simple else "SUBSCRIPTION_OR_MISSING_REVIEW",
                "cash_per_old_share":cash,"bonus_shares_per_1000":bonus,
                "share_multiplier_candidate":None if ratio is None else format(ratio,"f"),
                "explicit_source_amounts":values,
                "reference_value_residual_per_old_share":None if residual is None else format(residual,"f")})
    return out

class Ledger:
    def __init__(self,ids):
        self.ids=set(ids);self.rows=defaultdict(dict);self.leak=Counter()
    def add(self,ident,row):
        require(ident in self.ids,"UNEXPECTED_IDENTITY")
        if any(k in row for k in LEAK_FIELDS):self.leak[ident[0]+"/"+ident[3]]+=1
        raw_hash=digest(row)
        try:x=candidate(ident,row)
        except (ValueError,TypeError,KeyError,ArithmeticError) as exc:
            x={"status":"SCHEMA_REVIEW","error_code":str(exc) if re.fullmatch(r"[A-Z_]+",str(exc)) else "REVIEW_REQUIRED"}
        h=digest(x)
        v=self.rows[ident].setdefault(h,{"candidate":x,"source_row_hashes":set()})
        v["source_row_hashes"].add(raw_hash)
    def records(self):
        require(set(self.rows)==self.ids,"IDENTITY_CONSERVATION")
        for ident,vs in sorted(self.rows.items()):
            yield {"identity":ident,"status":"ECONOMIC_VARIANTS_REVIEW" if len(vs)>1 else next(iter(vs.values()))["candidate"]["status"],
                   "variants":[{"candidate_sha256":h,"candidate":v["candidate"],"source_row_hashes":sorted(v["source_row_hashes"])} for h,v in sorted(vs.items())],
                   "historical_available_at":None,"entitlement_verified":False,"model_admitted":False}

def parent_gate(path):
    raw=p.read_bounded(path,p.MAX);require(p.sha(raw)==PARENT_SHA,"V108C_PARENT_SHA")
    r=c.decode(raw)
    require(r["status"]=="V108C_ACTION_FIELD_SCHEMA_REVIEW_COMPLETE" and r["event_identity_sha256"]==a.a.FINAL_HASH
        and r["annual_eligible_identities"]==104 and r["annual_years_verified"]==5
        and r["frozen_field_review"]["observed_identities"]==8223 and r["frozen_field_review"]["missing_identities"]==0
        and r["frozen_field_review"]["raw_row_variant_identities"]==6 and r["approved_training_rows"]==r["approved_total_return_rows"]==0
        and r["http_requests"]==r["production_neon_writes"]==r["line_messages_sent"]==0 and r["model_release"]=="BLOCKED","PARENT_GATE")
    return r

def run(root,supplement,parent,out):
    root,parent,out=map(lambda x:Path(x).absolute(),(root,parent,out))
    require(root==parent.parent==out.parent and not out.exists() and not out.is_symlink()
        and not any(p._is_reparse(x) or not x.is_dir() or (x/".git").exists() for x in (root,*root.parents)),"PRIVATE_SCOPE")
    require(shutil.disk_usage(root).free>=1024**3,"FREE_DISK")
    r=parent_gate(parent);cal,_=a.h.g.f.resolve_calendar(root,supplement)
    ids,_,_=a.replay(root,cal);ledger=Ledger(ids);inv=c.Inventory(ids)
    def receive(ident,row):
        inv.add(ident,row);ledger.add(ident,row)
    _,diag=a.a.collect_expanded(root,ids,on_action_row=receive)
    require(json.loads(json.dumps(inv.result(),ensure_ascii=False))==r["frozen_field_review"] and diag==r["cash_receipt_diagnostics"],"V108C_REPLAY_PARITY")
    out.mkdir(exist_ok=False)
    h=hashlib.sha256();size=0;counts=defaultdict(Counter);reviews=[]
    with (out/"economics-candidates.jsonl").open("xb") as f:
        for x in ledger.records():
            m,s,d,k=x["identity"];counts[m+"/"+k][x["status"]]+=1
            if x["status"] in ("SCHEMA_REVIEW","ECONOMIC_VARIANTS_REVIEW"):
                if len(reviews)<30:reviews.append(x)
            raw=canon(x)+b"\n";size+=len(raw);require(size<=MAX_OUTPUT,"OUTPUT_CAP")
            f.write(raw);h.update(raw)
    require(sum(sum(v.values()) for v in counts.values())==8223,"OUTPUT_COUNT")
    path=out/"economics-candidates.jsonl"
    require(path.stat().st_size==size and p.sha(path.read_bytes())==h.hexdigest(),"OUTPUT_HASH")
    result={"status":"V108D_ECONOMIC_CANDIDATE_INVENTORY_COMPLETE","parent_report_sha256":PARENT_SHA,
        "event_identity_sha256":a.a.FINAL_HASH,"candidate_identities":8223,"candidate_sha256":h.hexdigest(),"candidate_bytes":size,
        "status_by_market_type":{k:dict(v) for k,v in sorted(counts.items())},
        "first_30_review_candidates":reviews,"excluded_latest_financial_field_observations":dict(ledger.leak),
        "latest_financial_values_not_emitted":True,"detail_pointers_not_fetched":True,
        "reference_arithmetic_not_entitlement":True,"historical_coverage_verified":False,
        "historical_announcement_vintage_verified":False,"adjusted_prices_generated":0,
        "approved_total_return_rows":0,"approved_training_rows":0,"http_requests":0,
        "production_neon_writes":0,"line_messages_sent":0,"trade_authorized":False,"model_release":"BLOCKED"}
    p.write_json(out/"report.json",result)
    return result

def main():
    ap=argparse.ArgumentParser(description=__doc__)
    for n in ("root","parent","output"):ap.add_argument("--"+n,type=Path,required=True)
    ap.add_argument("--supplement",type=Path);x=ap.parse_args()
    r=run(x.root,x.supplement,x.parent,x.output)
    print(json.dumps(r,ensure_ascii=False,indent=2,allow_nan=False));print(x.output/"report.json")

if __name__=="__main__":main()
