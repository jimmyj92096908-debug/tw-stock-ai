"""Descriptive retrospective notice-state episode study on authenticated raw OHLCV.

No causal control, no actual trades, no model selection or admission.
"""
import argparse
from collections import Counter,defaultdict
from decimal import Decimal as D
import hashlib
import json
from pathlib import Path
from scripts import v107_notice_session_research as f
from scripts.v51_research_snapshot import verify,NAME,BASELINE
from scripts.v51_technical_research import SNAPSHOT_HASH
from scripts.v51_expanded_cash_evidence import frozen_events,FINAL_HASH

e=f.e
p=f.p
require=p.require
PIN="c2cdcf981f6428ccfbd779e9e3b69f387553830fede881e7a175c297a04328d3"
SIZE=179334864
STATES={"ATTENTION_OBSERVED_LOOKBACK":197580,"SCHEDULED_DISPOSITION_CANDIDATE":17628,
        "POST_SCHEDULE_OBSERVATION":31527,"OVERLAPPING_SCHEDULE_CANDIDATES":1745}
HORIZONS=(5,20,60)
WARMUP=20

def check_parent(r):
    require(r["status"]=="V107F_RETROSPECTIVE_SESSION_CANDIDATES_COMPLETE"
        and r["event_identity_groups"]==35918 and r["calendar_sha256"]==f.EXPECTED_HASH
        and r["reference_sessions"]==1216 and r["sparse_candidate_rows"]==248480
        and r["state_counts"]==STATES and r["rows_by_market"]=={"tpex":123067,"twse":125413}
        and r["candidate_sha256"]==PIN and r["candidate_bytes"]==SIZE
        and r["approved_training_rows"]==0 and r["model_release"]=="BLOCKED","PARENT_GATE")

def episodes(calendar,rows):
    """First day of each contiguous run of the prioritized V107F state.
    Not necessarily the original announcement or a distinct disposition event.
    """
    idx={d:i for i,d in enumerate(calendar)}
    last=None
    for row in rows:
        m,s,d,st=(row[k] for k in ("market","stock_id","date","state"))
        require(m in ("twse","tpex") and e.eligible(s) and d in idx and st in STATES,"SESSION_IDENTITY")
        require(row["actual_trading_status"] is None and row["historical_available_at"] is None
                and row["historical_roster_verified"] is False and row["model_admitted"] is False,"SESSION_ADMISSION")
        i=idx[d];key=(m,s,i)
        require(last is None or key>last[0],"SESSION_ORDER")
        if last is None or key[:2]!=last[0][:2] or i!=last[0][2]+1 or st!=last[1]:
            yield key[:2],i,st
        last=(key,st)

def read_episodes(path,calendar):
    require(path.is_file() and not p._is_reparse(path) and path.stat().st_size==SIZE,"SESSION_FILE")
    h=hashlib.sha256();counts=Counter();markets=Counter()
    def stream():
        with path.open("rb") as fp:
            for line in fp:
                require(len(line)<=1024**2 and line.endswith(b"\n"),"SESSION_LINE")
                h.update(line)
                x=e.prior.decode(line)
                require(line==e.canonical(x)+b"\n","SESSION_CANONICAL")
                counts[x["state"]]+=1;markets[x["market"]]+=1
                yield x
    groups=defaultdict(list)
    for ident,i,st in episodes(calendar,stream()):
        groups[ident].append((i,st))
    require(h.hexdigest()==PIN and dict(counts)==STATES and dict(markets)=={"tpex":123067,"twse":125413},"SESSION_DIGEST")
    return groups

def metric(calendar,lookup,i,h,actions):
    """Anchor close to future close; no fill, no fees, raw prices only."""
    if i<WARMUP-1:return "LEFT_CENSORED",None
    if i+h>=len(calendar):return "RIGHT_CENSORED",None
    prior=calendar[i-WARMUP+1:i+1];future=calendar[i+1:i+h+1]
    if any(d not in lookup for d in prior):return "MISSING_HISTORY",None
    if any(d not in lookup for d in future):return "MISSING_OUTCOME",None
    # tuples are integer scaled OHLCV from authenticated snapshot
    pre=[lookup[d] for d in prior];post=[lookup[d] for d in future]
    base=D(pre[-1][3])
    high=max(x[1] for x in post);low=min(x[2] for x in post)
    total=sum(x[4] for x in pre)
    volume=D(sum(x[4] for x in post))*WARMUP/(D(total)*h) if total else None
    return "COMPLETE",{
        "raw_return":D(post[-1][3])/base-1,
        "mfe":max(D(0),D(high)/base-1),"mae":min(D(0),D(low)/base-1),
        "future_mean_volume_over_prior20":volume,
        "future_high_exceeds_prior20_high":high>max(x[1] for x in pre),
        "observed_action_in_path":any(d in actions for d in prior+future)}

class Stats:
    def __init__(self):
        self.counts=Counter();self.sums=defaultdict(D)
    def add(self,status,x):
        self.counts[status]+=1
        if x is None:return
        for k in ("raw_return","mfe","mae","future_mean_volume_over_prior20"):
            if x[k] is not None:
                self.counts[k+"_n"]+=1;self.sums[k]+=x[k]
        self.counts["positive_raw_return"]+=int(x["raw_return"]>0)
        self.counts["future_high_exceeds_prior20_high"]+=int(x["future_high_exceeds_prior20_high"])
    def result(self):
        n=self.counts["COMPLETE"]
        def ratio(a,b):return str(D(a)/b) if b else None
        return {"counts":dict(self.counts),"complete":n,
            "candidate_anchors":sum(self.counts[k] for k in ("COMPLETE","LEFT_CENSORED","RIGHT_CENSORED","MISSING_HISTORY","MISSING_OUTCOME","ISSUER_NOT_IN_SNAPSHOT")),
            "mean_raw_return":ratio(self.sums["raw_return"],n),
            "mean_mfe":ratio(self.sums["mfe"],n),"mean_mae":ratio(self.sums["mae"],n),
            "mean_volume_ratio":ratio(self.sums["future_mean_volume_over_prior20"],self.counts["future_mean_volume_over_prior20_n"]),
            "volume_ratio_n":self.counts["future_mean_volume_over_prior20_n"],
            "positive_return_fraction":ratio(self.counts["positive_raw_return"],n),
            "future_high_break_fraction":ratio(self.counts["future_high_exceeds_prior20_high"],n)}

class Study:
    def __init__(self):
        self.stats=defaultdict(Stats);self.anchors=Counter();self.disjoint=Counter()
    def issuer(self,calendar,ident,anchors,lookup,actions):
        # Freeze a greedy disjoint subset before checking future availability.
        # Entire prior20+outcome60 windows must be disjoint within each issuer.
        last_end=-1
        for i,st in anchors:
            year=calendar[i][:4];m=ident[0]
            self.anchors[st]+=1
            chosen=i-WARMUP+1>last_end
            if chosen:
                last_end=i+60;self.disjoint[st]+=1
            for h in HORIZONS:
                status,x=metric(calendar,lookup,i,h,actions) if lookup is not None else ("ISSUER_NOT_IN_SNAPSHOT",None)
                self.stats["all",st,h].add(status,x)
                self.stats["market:"+m,st,h].add(status,x)
                self.stats["anchor_year:"+year,st,h].add(status,x)
                if chosen:self.stats["disjoint60",st,h].add(status,x)
                if x is not None and not x["observed_action_in_path"]:
                    self.stats["no_observed_action_complete",st,h].add(status,x)
                if x is not None and x["observed_action_in_path"]:
                    self.stats["observed_action_complete",st,h].add(status,x)
    def result(self):
        for st,n in self.anchors.items():
            for h in HORIZONS:
                require(self.stats["all",st,h].result()["candidate_anchors"]==n,"ANCHOR_CONSERVATION")
                a=self.stats["all",st,h].counts["COMPLETE"]
                b=self.stats["no_observed_action_complete",st,h].counts["COMPLETE"]
                c=self.stats["observed_action_complete",st,h].counts["COMPLETE"]
                require(a==b+c,"ACTION_CONSERVATION")
        return [{"cohort":co,"state":st,"horizon":h,**s.result()} for (co,st,h),s in sorted(self.stats.items())]

def run(root,session,supplement,key):
    root=Path(root).absolute();session=Path(session).absolute()
    require(session.parent==root and not any(p._is_reparse(x) or not x.is_dir() or (x/".git").exists() for x in (root,session,*root.parents)),"PRIVATE_ROOT")
    parent=p.read_bounded(session/"report.json",p.MAX)
    check_parent(e.prior.decode(parent))
    cal,cal_source=f.resolve_calendar(root,supplement)
    groups=read_episodes(session/"session-candidates.jsonl",cal)
    identities=len(groups)
    event_ids,_=frozen_events(root,cal)
    actions=defaultdict(set)
    for m,s,d,k in event_ids:actions[m,s].add(d)
    study=Study();active=None;lookup={};matched_issuers=0;price_series=0
    def finish():
        nonlocal matched_issuers,price_series
        if active is None:return
        price_series+=1
        if active in groups:
            study.issuer(cal,active,groups.pop(active),lookup,actions[active])
            matched_issuers+=1
    def receive(row):
        nonlocal active,lookup
        ident=tuple(row[:2])
        if ident!=active:
            finish();active=ident;lookup={}
        if ident in groups:
            require(row[2] not in lookup,"DUPLICATE_PRICE")
            lookup[row[2]]=tuple(map(int,row[3].split(",")))
    footer=verify(root/NAME,key,cal,BASELINE,on_row=receive)
    require(footer["rows_sha256"]==SNAPSHOT_HASH,"PRICE_DIGEST")
    finish()
    unmatched=len(groups)
    for ident,anchors in groups.items():study.issuer(cal,ident,anchors,None,())
    require(matched_issuers+unmatched==identities,"ISSUER_CONSERVATION")
    return {"status":"V107G_RETROSPECTIVE_NOTICE_PRICE_STUDY_COMPLETE","session_sha256":PIN,
        "session_report_sha256":p.sha(parent),"snapshot_sha256":SNAPSHOT_HASH,"observed_action_sha256":FINAL_HASH,
        "calendar_sha256":f.EXPECTED_HASH,"calendar_supplement_directory":cal_source,
        "snapshot_stock_series":price_series,"notice_stock_series":identities,"matched_stock_series":matched_issuers,
        "unmatched_stock_series":unmatched,"episode_anchors_by_state":dict(study.anchors),
        "disjoint60_anchors_by_state":dict(study.disjoint),"results":study.result(),
        "anchor_definition":"first day of contiguous prioritized retrospective state; not unique events",
        "return_definition":"raw anchor close to horizon close; no execution or costs",
        "no_normal_control_group":True,"no_observed_action_not_proof_of_no_action":True,
        "overlapping_all_samples_not_independent":True,"disjoint_subset_not_independent_across_issuers":True,
        "historical_availability_verified":False,"historical_roster_verified":False,"corporate_actions_verified":False,
        "actual_release_verified":False,"volume_units_verified":False,"causal_effect_estimated":False,
        "model_fit_runs":0,"approved_training_rows":0,"approved_total_return_rows":0,"trade_authorized":False,
        "http_requests":0,"production_neon_writes":0,"line_messages_sent":0,"model_release":"BLOCKED"}

def main():
    from scripts.twse_archive_key_vault import load_archive_key_hex
    ap=argparse.ArgumentParser(description=__doc__)
    for n in ("root","session","vault","output"):ap.add_argument("--"+n,type=Path,required=True)
    ap.add_argument("--supplement",type=Path)
    a=ap.parse_args()
    require(a.output.absolute().parent==a.root.absolute() and a.output.suffix==".json" and not a.output.exists(),"OUTPUT_SCOPE")
    key=load_archive_key_hex(a.vault)
    try:r=run(a.root,a.session,a.supplement,key)
    finally:del key
    p.write_json(a.output,r)
    compact={**r,"results":[x for x in r["results"] if x["cohort"] in ("all","disjoint60","no_observed_action_complete")]}
    print(json.dumps(compact,ensure_ascii=False,indent=2,allow_nan=False))
    print(a.output)

if __name__=="__main__":main()
