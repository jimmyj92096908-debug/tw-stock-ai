"""Authenticated retrospective price-basis witnesses for simple action candidates.

No adjusted-price series, entitlement confirmation, or training labels.
"""
import argparse
from collections import Counter,defaultdict
from decimal import Decimal as D
from pathlib import Path
import json
import re
from scripts import v108_action_economics_candidates as d
from scripts.v51_research_snapshot import verify,NAME,BASELINE
from scripts.v51_technical_research import SNAPSHOT_HASH

p=d.p
require=p.require
PARENT_SHA="4ce01734431b5779bddd66f96845274e364f6dbc2a5f753e64908dd90cd1d2f2"
PIN="972f32cb7a402ae260a5b609a6b6a95dac4518658645a8d7baf19f608178139c"
SIZE=6271959
SIMPLE=("SIMPLE_EX_CANDIDATE","SIMPLE_REDUCTION_CANDIDATE")
COUNTS={"tpex/CAPITAL_REDUCTION":{"SIMPLE_REDUCTION_CANDIDATE":70,"COMPLEX_REDUCTION_REVIEW":17},
        "tpex/CASH_DIVIDEND_CANDIDATE":{"SIMPLE_EX_CANDIDATE":2786},
        "tpex/MIXED_OR_UNKNOWN":{"SIMPLE_EX_CANDIDATE":304,"SUBSCRIPTION_OR_MISSING_REVIEW":22},
        "tpex/RIGHTS_CANDIDATE":{"SIMPLE_EX_CANDIDATE":105,"SUBSCRIPTION_OR_MISSING_REVIEW":222},
        "twse/CAPITAL_REDUCTION":{"DETAIL_POINTER_ONLY":111},
        "twse/CASH_DIVIDEND_CANDIDATE":{"DETAIL_POINTER_ONLY":3943},
        "twse/MIXED_OR_UNKNOWN":{"DETAIL_POINTER_ONLY":313},
        "twse/RIGHTS_CANDIDATE":{"DETAIL_POINTER_ONLY":330}}

def parent_gate(folder):
    raw=p.read_bounded(folder/"report.json",p.MAX)
    require(p.sha(raw)==PARENT_SHA,"PARENT_SHA")
    r=d.c.decode(raw)
    require(r["status"]=="V108D_ECONOMIC_CANDIDATE_INVENTORY_COMPLETE"
        and r["event_identity_sha256"]==d.a.a.FINAL_HASH and r["candidate_identities"]==8223
        and r["candidate_sha256"]==PIN and r["candidate_bytes"]==SIZE
        and r["status_by_market_type"]==COUNTS and r["latest_financial_values_not_emitted"] is True
        and r["approved_training_rows"]==r["approved_total_return_rows"]==r["adjusted_prices_generated"]==0
        and r["http_requests"]==r["production_neon_writes"]==r["line_messages_sent"]==0
        and r["model_release"]=="BLOCKED","PARENT_GATE")

def load(folder):
    parent_gate(folder)
    path=folder/"economics-candidates.jsonl"
    require(path.is_file() and not p._is_reparse(path) and path.stat().st_size==SIZE,"CANDIDATE_FILE")
    raw=path.read_bytes()
    require(p.sha(raw)==PIN,"CANDIDATE_SHA")
    rows=[];counts=defaultdict(Counter);last=None
    for line in raw.splitlines(keepends=True):
        x=d.c.decode(line);require(line==d.canon(x)+b"\n","CANONICAL")
        ident=tuple(x["identity"])
        require(len(ident)==4 and (last is None or ident>last),"IDENTITY_ORDER")
        m,s,day,k=ident
        require(m in ("twse","tpex") and d.a.h.g.e.eligible(s),"IDENTITY_SCOPE")
        require(x["historical_available_at"] is None and x["entitlement_verified"] is False and x["model_admitted"] is False,"ADMISSION")
        vs=x["variants"]
        require(len(vs)==1 and vs[0]["candidate_sha256"]==d.digest(vs[0]["candidate"])
                and bool(vs[0]["source_row_hashes"]) and x["status"]==vs[0]["candidate"]["status"],"VARIANT")
        counts[m+"/"+k][x["status"]]+=1;rows.append(x);last=ident
    require(len(rows)==8223 and counts==COUNTS,"CANDIDATE_COUNTS")
    require(p.sha(d.a.a.enc([x["identity"] for x in rows]))==d.a.a.FINAL_HASH,"EVENT_UNION")
    return rows

def number(x):
    if not isinstance(x,str) or not re.fullmatch(r"[0-9]{1,16}(?:\.[0-9]{1,16})?",x):
        return None
    return D(x)

def economics(x):
    vals=[number(x.get(k)) for k in ("prior_close_candidate","reference_price_candidate","cash_per_old_share","share_multiplier_candidate")]
    if any(v is None for v in vals):return "MISSING_NUMERIC",None
    prev,ref,cash,mult=vals
    if min(prev,ref,mult)<=0 or cash>=prev:return "INVALID_SIMPLE_ECONOMICS",None
    if x["status"]=="SIMPLE_EX_CANDIDATE":
        if mult<1 or (cash==0 and mult==1):return "INVALID_SIMPLE_ECONOMICS",None
    elif x["status"]=="SIMPLE_REDUCTION_CANDIDATE":
        if mult>1 or (cash==0 and mult==1):return "INVALID_SIMPLE_ECONOMICS",None
    else:raise ValueError("SIMPLE_STATUS")
    residual=mult*ref+cash-prev
    require(x.get("reference_value_residual_per_old_share") is not None and
            D(x["reference_value_residual_per_old_share"])==residual,"RESIDUAL_PARITY")
    # Numerical display sensitivity only, not exchange tick or entitlement proof.
    status="EXACT_REFERENCE_ARITHMETIC" if residual==0 else (
        "WITHIN_HALF_CENT_REFERENCE_SENSITIVITY" if abs(residual)<=mult*D(".005") else
        "REFERENCE_ARITHMETIC_DIFFERS")
    return status,(prev,ref,cash,mult)

def witness(calendar,index,ident,x,lookup,other_dates):
    day=ident[2];i=index.get(day)
    if i is None:return "EVENT_OUTSIDE_REFERENCE_CALENDAR",None
    if x["status"]=="SIMPLE_REDUCTION_CANDIDATE":
        stop=index.get(x["stop_date_candidate"])
        if stop is None or not 0<stop<i:return "STOP_BOUNDARY_UNVERIFIED",None
        j=stop-1
        if any(calendar[n] in lookup for n in range(stop,i)):
            return "BAR_DURING_SCHEDULED_STOP",None
    else:
        if i==0:return "LEFT_CENSORED",None
        j=i-1
    if any(calendar[j]<z<=day for z in other_dates):
        return "OTHER_OBSERVED_ACTION_IN_BRIDGE",None
    if calendar[j] not in lookup or day not in lookup:return "MISSING_BRIDGE_BAR",None
    vals=economics(x)[1]
    if vals is None:return "INVALID_ECONOMICS",None
    prev,ref,cash,mult=vals
    before=D(lookup[calendar[j]])/10000;after=D(lookup[day])/10000
    if before!=prev:return "PRIOR_CLOSE_MISMATCH",None
    # All three quantities are retrospective diagnostics, not executable returns.
    return "BRIDGE_PRIOR_CLOSE_MATCH",{
        "raw_close_change":after/before-1,
        "reference_relative_close_change":after/ref-1,
        "theoretical_holding_value_change":(mult*after+cash)/before-1}

class Study:
    def __init__(self,cal,rows):
        self.cal=cal;self.index={x:i for i,x in enumerate(cal)}
        require(len(self.index)==len(cal) and sorted(self.index)==cal,"CALENDAR")
        self.groups=defaultdict(list);self.dates=defaultdict(Counter);self.visited=set()
        self.counts=defaultdict(Counter);self.sums=defaultdict(lambda:defaultdict(D))
        for row in rows:
            ident=tuple(row["identity"]);key=ident[:2]
            self.dates[key][ident[2]]+=1
            if row["status"] in SIMPLE:self.groups[key].append(row)
        self.total=sum(len(v) for v in self.groups.values())
    def issuer(self,key,lookup):
        if key not in self.groups:return
        require(key not in self.visited,"DUPLICATE_ISSUER")
        self.visited.add(key)
        for row in self.groups[key]:
            ident=tuple(row["identity"]);x=row["variants"][0]["candidate"]
            group=ident[0]+"/"+ident[3];counts=self.counts[group]
            counts["simple_candidates"]+=1
            r,vals=economics(x);counts["reference/"+r]+=1
            if vals is None:status,metrics="INVALID_ECONOMICS",None
            elif lookup is None:status,metrics="ISSUER_NOT_IN_SNAPSHOT",None
            elif self.dates[key][ident[2]]>1:status,metrics="SAME_DATE_ACTION_COLLISION",None
            else:
                status,metrics=witness(self.cal,self.index,ident,x,lookup,
                    set(self.dates[key])-{ident[2]})
            counts["bridge/"+status]+=1
            if metrics is not None:
                counts["joint/"+r]+=1
                for k,val in metrics.items():self.sums[group][k]+=val
    def result(self):
        for key in sorted(self.groups):
            if key not in self.visited:self.issuer(key,None)
        out={}
        for k,c in sorted(self.counts.items()):
            n=c["simple_candidates"]
            require(sum(v for s,v in c.items() if s.startswith("reference/"))==n and
                sum(v for s,v in c.items() if s.startswith("bridge/"))==n,"GROUP_CONSERVATION")
            matched=c["bridge/BRIDGE_PRIOR_CLOSE_MATCH"]
            require(sum(v for s,v in c.items() if s.startswith("joint/"))==matched,"JOINT_CONSERVATION")
            out[k]={"counts":dict(c),"mean_bridge_diagnostics":{x:str(y/matched) for x,y in self.sums[k].items()} if matched else {}}
        require(sum(x["counts"]["simple_candidates"] for x in out.values())==self.total,"TOTAL_CONSERVATION")
        return out

def run(root,parent,supplement,key):
    root,parent=map(lambda x:Path(x).absolute(),(root,parent))
    require(parent.parent==root and not any(p._is_reparse(x) or not x.is_dir() or (x/".git").exists()
                for x in (root,parent,*root.parents)),"PRIVATE_SCOPE")
    rows=load(parent)
    cal,src=d.a.h.g.f.resolve_calendar(root,supplement)
    study=Study(cal,rows);require(study.total==3265,"SIMPLE_COUNT")
    active=None;lookup={};count=0;series=0;total=sum(BASELINE.values())
    def finish():
        nonlocal series
        if active is not None:study.issuer(active,lookup);series+=1
    def receive(row):
        nonlocal active,lookup,count
        ident=tuple(row[:2])
        if ident!=active:finish();active=ident;lookup={}
        if ident in study.groups:
            require(row[2] not in lookup,"DUPLICATE_BAR")
            lookup[row[2]]=int(row[3].split(",")[3])
        count+=1
        if count%50000==0 or count==total:print(f"PRICE PROGRESS {count:,}/{total:,}",flush=True)
    print("V108E AUTHENTICATED PRICE SCAN START",flush=True)
    footer=verify(root/NAME,key,cal,BASELINE,on_row=receive)
    require(footer["rows_sha256"]==SNAPSHOT_HASH,"PRICE_DIGEST");finish()
    require(count==total and series==1533,"SNAPSHOT_COUNTS")
    out=study.result()
    return {"status":"V108E_RETROSPECTIVE_PRICE_BASIS_WITNESSES_COMPLETE",
        "parent_report_sha256":PARENT_SHA,"economics_candidate_sha256":PIN,"snapshot_sha256":SNAPSHOT_HASH,
        "calendar_sha256":d.a.h.g.f.EXPECTED_HASH,"calendar_supplement_directory":src,
        "authenticated_price_rows":count,"snapshot_stock_series":series,"all_event_candidates":len(rows),
        "simple_candidates":study.total,"by_market_type":out,
        "half_cent_sensitivity_not_exchange_tick_rule":True,"stop_interval_absence_not_halt_proof":True,
        "no_observed_other_action_not_proof_of_absence":True,"reference_change_not_total_return":True,
        "theoretical_holding_value_not_realized_return":True,"historical_coverage_verified":False,
        "historical_announcement_vintage_verified":False,"entitlement_verified":False,
        "adjusted_prices_generated":0,"approved_total_return_rows":0,"approved_training_rows":0,
        "http_requests":0,"production_neon_writes":0,"line_messages_sent":0,"trade_authorized":False,"model_release":"BLOCKED"}

def main():
    from scripts.twse_archive_key_vault import load_archive_key_hex
    ap=argparse.ArgumentParser(description=__doc__)
    for n in ("root","parent","vault","output"):ap.add_argument("--"+n,type=Path,required=True)
    ap.add_argument("--supplement",type=Path);x=ap.parse_args()
    require(x.output.absolute().parent==x.root.absolute() and x.output.suffix==".json" and
        not x.output.exists() and not x.output.is_symlink(),"OUTPUT_SCOPE")
    key=load_archive_key_hex(x.vault)
    try:r=run(x.root,x.parent,x.supplement,key)
    finally:del key
    p.write_json(x.output,r)
    print(json.dumps(r,ensure_ascii=False,indent=2,allow_nan=False));print(x.output)

if __name__=="__main__":main()
