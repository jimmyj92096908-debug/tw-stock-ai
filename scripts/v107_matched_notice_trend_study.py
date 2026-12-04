"""Retrospective same-date matched notice/trend study; no training or trading."""
import argparse
from collections import Counter,defaultdict
from decimal import Decimal as D
import hashlib
import json
from pathlib import Path
from scripts import v107_notice_price_event_study as g

p=g.p
require=p.require
PARENT_SHA="862e4fc14bffd397e306fb03a46a75aeda0e60dab25bfc595777dfd15014d04a"
ANCHORS={"ATTENTION_OBSERVED_LOOKBACK":8166,"SCHEDULED_DISPOSITION_CANDIDATE":2158,
         "POST_SCHEDULE_OBSERVATION":1853,"OVERLAPPING_SCHEDULE_CANDIDATES":280}
WARMUP=65
HORIZONS=g.HORIZONS
# Fixed coarse bins, not optimized to the inspected years.
MOMENTUM=(-10,0,10,25)
RANGE=(3,6,10)
VOLUME=(75,150,300)
MAX_BUCKETS=12457

def bucket(num,den,edges):
    require(den>0,"FEATURE_DENOMINATOR")
    return sum(num*100>=den*x for x in edges)

def prefix(values):
    out=[0]
    for x in values:out.append(out[-1]+x)
    return out

class History:
    def __init__(self,cal,lookup):
        self.rows=[lookup.get(d) for d in cal]
        self.missing=prefix([int(x is None) for x in self.rows])
        self.close=prefix([x[3] if x else 0 for x in self.rows])
        self.ranges=prefix([x[1]-x[2] if x else 0 for x in self.rows])
        self.volume=prefix([x[4] if x else 0 for x in self.rows])
    def feature(self,i):
        if i<WARMUP-1:return "LEFT_CENSORED",None
        if self.missing[i+1]!=self.missing[i-WARMUP+1]:return "MISSING_HISTORY",None
        c=self.rows[i][3];old=self.rows[i-20][3]
        ma20=self.close[i+1]-self.close[i-19]
        ma60=self.close[i+1]-self.close[i-59]
        prev20=self.close[i-4]-self.close[i-24]
        v5=self.volume[i+1]-self.volume[i-4]
        prevv20=self.volume[i-4]-self.volume[i-24]
        if prevv20<=0:return "UNKNOWN_VOLUME_BASE",None
        trend="BULLISH_ALIGNMENT" if c*20>=ma20 and ma20*3>ma60 and ma20>prev20 else "OTHER_ALIGNMENT"
        return "COMPLETE",(trend,bucket(c-old,old,MOMENTUM),
            bucket(self.ranges[i+1]-self.ranges[i-19],ma20,RANGE),
            bucket(v5*4,prevv20,VOLUME))

def read_sessions(path,cal):
    require(path.is_file() and not p._is_reparse(path) and path.stat().st_size==g.SIZE,"SESSION_FILE")
    h=hashlib.sha256();counts=Counter();markets=Counter();observed=defaultdict(set)
    idx={d:i for i,d in enumerate(cal)}
    def stream():
        with path.open("rb") as fp:
            for line in fp:
                require(len(line)<=1024**2 and line.endswith(b"\n"),"SESSION_LINE")
                h.update(line);x=g.e.prior.decode(line)
                require(line==g.e.canonical(x)+b"\n","SESSION_CANONICAL")
                counts[x["state"]]+=1;markets[x["market"]]+=1
                observed[x["market"],x["stock_id"]].add(idx[x["date"]])
                yield x
    anchors=defaultdict(list)
    for ident,i,st in g.episodes(cal,stream()):anchors[ident].append((i,st))
    require(h.hexdigest()==g.PIN and dict(counts)==g.STATES and dict(markets)=={"tpex":123067,"twse":125413},"SESSION_DIGEST")
    require(sum(len(v) for v in observed.values())==248480 and len(anchors)==1782,"SESSION_PARITY")
    require(Counter(st for a in anchors.values() for _,st in a)==ANCHORS,"ANCHOR_PARITY")
    return anchors,observed

def rank(ident,day):
    return hashlib.sha256(("v107h-fixed-control-v1|"+ident[0]+"|"+day+"|"+ident[1]).encode()).hexdigest()

def outcomes(cal,lookup,i,actions):
    prior_action=any(d in actions for d in cal[max(0,i-WARMUP+1):i+1])
    out={}
    for h in HORIZONS:
        status,x=g.metric(cal,lookup,i,h,actions)
        if x is not None:x={**x,"observed_action_in_path":x["observed_action_in_path"] or prior_action}
        out[h]=status,x
    return out

class PairStats:
    def __init__(self):
        self.counts=Counter();self.sums=defaultdict(D)
    def add(self,t,c):
        self.counts["matched_pairs"]+=1
        ts,x=t;cs,y=c
        self.counts["event_"+ts]+=1;self.counts["comparison_"+cs]+=1
        if x is None or y is None:return
        self.counts["complete_pairs"]+=1
        for k in ("raw_return","mfe","mae"):
            self.sums["event_"+k]+=x[k];self.sums["comparison_"+k]+=y[k]
            self.sums["delta_"+k]+=x[k]-y[k]
        self.counts["event_positive"]+=int(x["raw_return"]>0)
        self.counts["comparison_positive"]+=int(y["raw_return"]>0)
        self.counts["event_high_break"]+=int(x["future_high_exceeds_prior20_high"])
        self.counts["comparison_high_break"]+=int(y["future_high_exceeds_prior20_high"])
        if not x["observed_action_in_path"] and not y["observed_action_in_path"]:
            self.counts["both_no_observed_action"]+=1
            self.sums["no_observed_action_delta_return"]+=x["raw_return"]-y["raw_return"]
    def result(self):
        n=self.counts["complete_pairs"];a=self.counts["both_no_observed_action"]
        def mean(v,n):return str(v/n) if n else None
        return {"counts":dict(self.counts),
                **{"mean_"+k:mean(self.sums[k],n) for k in
                    ("event_raw_return","comparison_raw_return","delta_raw_return","event_mfe","comparison_mfe","delta_mfe","event_mae","comparison_mae","delta_mae")},
                **{k+"_fraction":mean(D(self.counts[k]),n) for k in ("event_positive","comparison_positive","event_high_break","comparison_high_break")},
                "mean_no_observed_action_delta_return":mean(self.sums["no_observed_action_delta_return"],a)}

class Study:
    def __init__(self,cal,anchors,observed):
        self.cal=cal;self.anchors=anchors;self.observed=observed
        self.target_dates=defaultdict(set)
        for ident,aa in anchors.items():
            for i,_ in aa:self.target_dates[ident[0]].add(i)
        self.controls={};self.events=[];self.status=defaultdict(Counter)
        self.disjoint=Counter();self.matched_issuers=set();self.needed=set();self.frozen=False
    def issuer(self,ident,lookup,actions):
        require(not self.frozen,"EVENT_PHASE_CLOSED")
        if ident not in self.anchors or not g.e.eligible(ident[1]):return
        cal=self.cal;hist=History(cal,lookup);aa=self.anchors.get(ident,())
        last_end=-1
        if aa:self.matched_issuers.add(ident)
        for i,st in aa:
            chosen=i-WARMUP+1>last_end
            if chosen:last_end=i+60;self.disjoint[st]+=1
            status,feat=hist.feature(i);self.status[st][status]+=1
            if feat is not None:
                key=(ident[0],i,*feat)
                self.events.append((ident,i,st,chosen,key,outcomes(cal,lookup,i,actions)))
    def freeze(self):
        require(not self.frozen,"EVENT_PHASE_CLOSED")
        self.needed={x[4] for x in self.events}
        require(len(self.needed)<=MAX_BUCKETS,"CONTROL_BUCKET_CAP")
        self.target_dates=defaultdict(set)
        for k in self.needed:self.target_dates[k[0]].add(k[1])
        self.frozen=True
    def comparator(self,ident,lookup,actions):
        require(self.frozen,"EVENT_PHASE_NOT_FROZEN")
        if not g.e.eligible(ident[1]):return
        cal=self.cal;hist=History(cal,lookup);occupied=self.observed.get(ident,set())
        # Only the contemporaneous retrospective state and past features
        # determine comparator eligibility. Never inspect later notices or
        # outcome availability to choose a replacement.
        for i in sorted(self.target_dates.get(ident[0],())):
            if i in occupied:continue
            _,feat=hist.feature(i)
            if feat is None:continue
            key=(ident[0],i,*feat)
            if key not in self.needed:continue
            r=rank(ident,cal[i])
            old=self.controls.get(key)
            if old is None or r<old[0]:
                require(old is not None or len(self.controls)<MAX_BUCKETS,"CONTROL_BUCKET_CAP")
                self.controls[key]=(r,ident,outcomes(cal,lookup,i,actions))
    def result(self):
        require(self.frozen,"EVENT_PHASE_NOT_FROZEN")
        status={k:Counter(v) for k,v in self.status.items()}
        for ident,aa in self.anchors.items():
            if ident not in self.matched_issuers:
                for i,st in aa:status.setdefault(st,Counter())["ISSUER_NOT_IN_SNAPSHOT"]+=1
        stats=defaultdict(PairStats);unmatched=Counter();matched=Counter();uses=Counter()
        for ident,i,st,chosen,key,t in self.events:
            c=self.controls.get(key)
            if c is None:unmatched[st]+=1;continue
            _,cid,co=c
            require(cid!=ident,"SELF_MATCH")
            uses[cid,i]+=1;matched[st]+=1
            for h in HORIZONS:
                cohorts=["all","trend:"+key[2],"year:"+self.cal[i][:4],"market:"+ident[0]]
                if chosen:cohorts.append("event_disjoint60")
                for label in cohorts:stats[label,st,h].add(t[h],co[h])
        for st,n in ANCHORS.items():
            require(sum(status[st].values())==n,"ANCHOR_CONSERVATION")
            require(matched[st]+unmatched[st]==status[st]["COMPLETE"],"MATCH_CONSERVATION")
        return {"prehistory_status_by_state":{k:dict(v) for k,v in status.items()},
                "matched_pairs_by_state":dict(matched),"no_comparator_by_state":dict(unmatched),
                "event_disjoint_anchor_counts":dict(self.disjoint),"control_buckets":len(self.controls),
                "unique_comparator_issuer_dates":len(uses),"maximum_comparator_reuse":max(uses.values(),default=0),
                "results":[{"cohort":co,"state":st,"horizon":h,**x.result()} for (co,st,h),x in sorted(stats.items())]}

def parent_gate(path):
    raw=p.read_bounded(path,p.MAX)
    require(p.sha(raw)==PARENT_SHA,"V107G_PARENT_SHA")
    r=g.e.prior.decode(raw)
    require(r["status"]=="V107G_RETROSPECTIVE_NOTICE_PRICE_STUDY_COMPLETE"
        and r["episode_anchors_by_state"]==ANCHORS and r["snapshot_stock_series"]==1533
        and r["matched_stock_series"]==1398 and r["unmatched_stock_series"]==384
        and r["snapshot_sha256"]==g.SNAPSHOT_HASH and r["session_sha256"]==g.PIN
        and r["approved_training_rows"]==r["approved_total_return_rows"]==0
        and r["model_release"]=="BLOCKED","V107G_PARENT_GATE")

def run(root,session,supplement,parent,key):
    root,session,parent=map(lambda x:Path(x).absolute(),(root,session,parent))
    require(session.parent==parent.parent==root and not any(p._is_reparse(x) or not x.is_dir() or (x/".git").exists() for x in (root,session,*root.parents)),"PRIVATE_ROOT")
    parent_gate(parent)
    g.check_parent(g.e.prior.decode(p.read_bounded(session/"report.json",p.MAX)))
    print("CALENDAR AND NOTICE VERIFICATION START",flush=True)
    cal,src=g.f.resolve_calendar(root,supplement)
    anchors,observed=read_sessions(session/"session-candidates.jsonl",cal)
    ids,_=g.frozen_events(root,cal);actions=defaultdict(set)
    for m,s,d,k in ids:actions[m,s].add(d)
    study=Study(cal,anchors,observed)
    def scan(callback,label):
        active=None;lookup={};series=0;count=0;total=sum(g.BASELINE.values())
        def finish():
            nonlocal series
            if active is not None:
                callback(active,lookup,actions[active]);series+=1
        def receive(row):
            nonlocal active,lookup,count
            ident=tuple(row[:2])
            if ident!=active:finish();active=ident;lookup={}
            require(row[2] not in lookup,"DUPLICATE_PRICE")
            lookup[row[2]]=tuple(map(int,row[3].split(",")))
            count+=1
            if count%50000==0 or count==total:
                print(f"{label} PRICE PROGRESS {count:,}/{total:,}",flush=True)
        print(label+" START",flush=True)
        footer=g.verify(root/g.NAME,key,cal,g.BASELINE,on_row=receive)
        require(footer["rows_sha256"]==g.SNAPSHOT_HASH,"PRICE_DIGEST");finish()
        require(series==1533 and count==total,"ISSUER_PARITY")
        print(label+" SNAPSHOT VERIFICATION PASS",flush=True)
        return series
    series=scan(study.issuer,"EVENT")
    require(len(study.matched_issuers)==1398,"MATCHED_ISSUER_PARITY")
    study.freeze()
    scan(study.comparator,"COMPARATOR")
    return {"status":"V107H_RETROSPECTIVE_MATCHED_TREND_STUDY_COMPLETE","parent_report_sha256":PARENT_SHA,
        "snapshot_sha256":g.SNAPSHOT_HASH,"session_sha256":g.PIN,"calendar_sha256":g.f.EXPECTED_HASH,
        "authenticated_snapshot_passes":2,"snapshot_stock_series":series,"matched_notice_stock_series":len(study.matched_issuers),
        "warmup_reference_sessions":WARMUP,"momentum_bin_percent":MOMENTUM,"range_bin_percent":RANGE,
        "volume_ratio_bin_percent":VOLUME,**study.result(),
        "control_definition":"same market/date and coarse past trend, return, range and volume strata; no observed V107F row at anchor",
        "controls_not_certified_normal":True,"control_reuse_permitted":True,
        "comparison_selected_without_future_outcome_or_notice_filter":True,"event_disjoint_not_cross_issuer_independent":True,
        "historical_availability_verified":False,"historical_roster_verified":False,
        "corporate_actions_verified":False,"causal_effect_estimated":False,"out_of_sample_verified":False,
        "model_fit_runs":0,"approved_training_rows":0,"approved_total_return_rows":0,"trade_authorized":False,
        "http_requests":0,"production_neon_writes":0,"line_messages_sent":0,"model_release":"BLOCKED"}

def main():
    from scripts.twse_archive_key_vault import load_archive_key_hex
    ap=argparse.ArgumentParser(description=__doc__)
    for n in ("root","session","parent","vault","output"):ap.add_argument("--"+n,type=Path,required=True)
    ap.add_argument("--supplement",type=Path);a=ap.parse_args()
    require(a.output.absolute().parent==a.root.absolute() and a.output.suffix==".json" and not a.output.exists(),"OUTPUT_SCOPE")
    key=load_archive_key_hex(a.vault)
    try:r=run(a.root,a.session,a.supplement,a.parent,key)
    finally:del key
    p.write_json(a.output,r)
    compact={**r,"results":[x for x in r["results"] if x["cohort"] in ("all","event_disjoint60","trend:BULLISH_ALIGNMENT") and x["horizon"]==60]}
    print(json.dumps(compact,ensure_ascii=False,indent=2,allow_nan=False));print(a.output)

if __name__=="__main__":main()
