"""Retrospective market breadth from authenticated local raw OHLCV.

Observed-action masks are retrospective, not historical availability evidence.
No official index, roster certification, adjusted prices or model admission.
"""
import argparse
from collections import Counter,defaultdict
from pathlib import Path
import json
from scripts import v108_price_basis_witness as e

p=e.p
require=p.require
WINDOWS=(1,20,60,120)
PARENT_SHA="36b2634efed46873d3b9fff2ad65d77b8a1b6cdf60a2a8ecd75cb1abdbAA172E".lower()

def gate(path):
    raw=p.read_bounded(path,p.MAX)
    require(p.sha(raw)==PARENT_SHA,"V108J_PARENT_SHA")
    r=e.d.c.decode(raw)
    require(r["status"]=="V108J_BATCH_COMPLETE" and r["economics_candidate_sha256"]==e.PIN
        and r["saved_jobs"]==96 and r["remaining_jobs"]==4485 and r["prior_pilot_candidates"]==5
        and r["date_verified_candidates"]==r["approved_training_rows"]==r["approved_total_return_rows"]==0
        and r["production_neon_writes"]==r["line_messages_sent"]==0 and r["model_release"]=="BLOCKED","PARENT_GATE")

class Breadth:
    def __init__(self,calendar):
        self.cal=list(calendar);self.idx={d:j for j,d in enumerate(calendar)}
        require(len(self.idx)==len(self.cal) and sorted(self.idx)==self.cal,"CALENDAR")
        self.data=defaultdict(Counter);self.seen=set();self.bars=0
    def issuer(self,key,lookup,actions):
        require(key not in self.seen and key[0] in ("twse","tpex"),"ISSUER")
        self.seen.add(key);self.bars+=len(lookup)
        require(set(lookup)<=self.idx.keys(),"BAR_DATE")
        action_idx={self.idx[d] for d in actions if d in self.idx}
        closes=[];highs=[];lows=[];consecutive=0;last_action=-1
        for j,d in enumerate(self.cal):
            if j in action_idx:last_action=j
            if d not in lookup:
                closes.clear();highs.clear();lows.clear();consecutive=0;continue
            o,h,l,c,v=lookup[d]
            require(0<l<=min(o,c)<=max(o,c)<=h and v>=0,"OHLCV")
            consecutive+=1;closes.append(c);highs.append(h);lows.append(l)
            # Only aggregate counts, never emit per-stock plaintext bars.
            z=self.data[key[0],d];z["observed_bars"]+=1
            z["positive_volume_bars"]+=int(v>0)
            for w in WINDOWS:
                prefix=str(w)+"/"
                if consecutive<w+1:continue
                z[prefix+"eligible"]+=1
                if w==1:
                    change=c-closes[-2]
                    metric="advance" if change>0 else "decline" if change<0 else "unchanged"
                else:
                    delta=c*w-sum(closes[-w:])
                    metric="above_ma" if delta>0 else "below_ma" if delta<0 else "at_ma"
                z[prefix+metric]+=1
                if w>1:
                    z[prefix+"new_close_high"]+=int(c>max(closes[-w-1:-1]))
                    z[prefix+"new_close_low"]+=int(c<min(closes[-w-1:-1]))
                if last_action<j-w:
                    z[prefix+"no_observed_action_eligible"]+=1
                    z[prefix+"no_observed_action_"+metric]+=1
                    if w>1:
                        z[prefix+"no_observed_action_new_close_high"]+=int(c>max(closes[-w-1:-1]))
                        z[prefix+"no_observed_action_new_close_low"]+=int(c<min(closes[-w-1:-1]))
            if len(closes)>121:
                closes.pop(0);highs.pop(0);lows.pop(0)
    def result(self):
        rows=[]
        for m in ("twse","tpex"):
            for d in self.cal:
                c=self.data[m,d];out={"market":m,"date":d,"observed_bars":c["observed_bars"],
                    "positive_volume_bars":c["positive_volume_bars"],"windows":{}}
                for w in WINDOWS:
                    prefix=str(w)+"/";metrics=("advance","decline","unchanged") if w==1 else ("above_ma","below_ma","at_ma")
                    variants={}
                    for name,tag in (("raw",""),("no_observed_action","no_observed_action_")):
                        n=c[prefix+tag+"eligible"];values={k:c[prefix+tag+k] for k in metrics}
                        require(sum(values.values())==n<=c["observed_bars"],"BREADTH_COUNT")
                        if w>1:
                            values.update({k:c[prefix+tag+k] for k in ("new_close_high","new_close_low")})
                            require(values["new_close_high"]+values["new_close_low"]<=n,"EXTREMA_COUNT")
                        variants[name]={"eligible":n,**values,
                            "percent_"+metrics[0]:round(100*values[metrics[0]]/n,6) if n else None}
                    require(variants["no_observed_action"]["eligible"]<=variants["raw"]["eligible"],"MASK_COUNT")
                    out["windows"][str(w)]=variants
                rows.append(out)
        require(sum(r["observed_bars"] for r in rows)==self.bars,"BAR_CONSERVATION")
        return rows

def run(root,parent,ledger,supplement,key):
    root,parent,ledger=map(lambda x:Path(x).absolute(),(root,parent,ledger))
    require(root==parent.parent==ledger.parent and not any(p._is_reparse(x) or not x.is_dir() or (x/".git").exists()
        for x in (root,ledger,*root.parents)),"PRIVATE_SCOPE")
    gate(parent);events=e.load(ledger);actions=defaultdict(set)
    for row in events:
        m,s,d,k=row["identity"];actions[m,s].add(d)
    cal,src=e.d.a.h.g.f.resolve_calendar(root,supplement)
    b=Breadth(cal);active=None;lookup={};count=0;total=sum(e.BASELINE.values())
    def finish():
        if active is not None:b.issuer(active,lookup,actions[active])
    def receive(row):
        nonlocal active,lookup,count
        ident=tuple(row[:2])
        if ident!=active:finish();active=ident;lookup={}
        require(row[2] not in lookup,"DUPLICATE_BAR")
        lookup[row[2]]=tuple(map(int,row[3].split(",")))
        count+=1
        if count%50000==0 or count==total:print(f"V109A PRICE PROGRESS {count:,}/{total:,}",flush=True)
    footer=e.verify(root/e.NAME,key,cal,e.BASELINE,on_row=receive)
    require(footer["rows_sha256"]==e.SNAPSHOT_HASH,"SNAPSHOT_HASH");finish()
    require(count==total==1778742 and b.bars==count and len(b.seen)==1533 and len(cal)==1216,"SNAPSHOT_COUNTS")
    rows=b.result()
    return {"status":"V109A_RETROSPECTIVE_MARKET_BREADTH_COMPLETE","parent_report_sha256":PARENT_SHA,
        "economics_candidate_sha256":e.PIN,"snapshot_sha256":e.SNAPSHOT_HASH,
        "calendar_sha256":e.d.a.h.g.f.EXPECTED_HASH,"calendar_supplement_directory":src,
        "authenticated_price_rows":count,"snapshot_stock_series":len(b.seen),"reference_sessions":len(cal),
        "market_session_rows":len(rows),"observed_event_identities":len(events),"windows":list(WINDOWS),
        "denominator":"observed snapshot series with contiguous reference-session history, not listed population",
        "ma_requires_extra_prior_session":True,"action_mask_includes_lookback_boundary":True,
        "raw_close_high_not_intraday_high":True,"retrospective_action_mask_not_point_in_time":True,
        "missing_bars_not_zero_or_suspension_proof":True,"historical_roster_verified":False,
        "corporate_actions_verified":False,"official_index_verified":False,"historical_availability_verified":False,
        "approved_training_rows":0,"approved_total_return_rows":0,"model_fit_runs":0,"http_requests":0,
        "production_neon_writes":0,"line_messages_sent":0,"trade_authorized":False,"model_release":"BLOCKED",
        "rows":rows}

def main():
    from scripts.twse_archive_key_vault import load_archive_key_hex
    ap=argparse.ArgumentParser(description=__doc__)
    for n in ("root","parent","ledger","vault","output"):ap.add_argument("--"+n,type=Path,required=True)
    ap.add_argument("--supplement",type=Path);x=ap.parse_args()
    require(x.output.absolute().parent==x.root.absolute() and x.output.suffix==".json"
        and not x.output.exists() and not x.output.is_symlink(),"OUTPUT_SCOPE")
    key=load_archive_key_hex(x.vault)
    try:r=run(x.root,x.parent,x.ledger,x.supplement,key)
    finally:del key
    p.write_json(x.output,r)
    print(json.dumps({**r,"rows":[z for z in r["rows"] if z["date"]==r["rows"][-1]["date"]]},ensure_ascii=False,indent=2,allow_nan=False))
    print(x.output)

if __name__=="__main__":main()
