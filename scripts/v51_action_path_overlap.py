"""Diagnostic overlap with observed action candidates; not an adjustment or training filter."""
import argparse
from bisect import bisect_left,bisect_right
from collections import Counter,defaultdict
import hashlib
import json
from pathlib import Path
from scripts.v51_action_receipt_review import audit
from scripts.v51_raw_label_readiness import Paths,analyze,HORIZONS,FACTOR_HASH
from scripts.v51_research_snapshot import NAME,BASELINE,enc
from scripts.v51_raw_factor_snapshot import OUTPUT,EXPECTED
from scripts.v51_technical_research import SNAPSHOT_HASH
from scripts.v51_issuer_depth import load_frozen_calendar,EXPECTED_HASH

EXPECTED_EVENTS={"twse":901,"tpex":2823}
EXPECTED_PATH_HASHES={"5":"11ec8e27e6bcb7d2157e155caae27d4700d049eab63979165178134b29158f9d",
                      "20":"29ad30f40720807958350bc46760ff95b5a3b24b42ba45950915de7ab23953c2"}
BUCKETS=("no_observed_candidate","entry_only","after_entry_only","entry_and_after_entry")

class Overlap(Paths):
    def __init__(self,calendar,events):
        super().__init__(calendar)
        self.events=tuple(events)
        if len(self.events)>100000 or len(set(self.events))!=len(self.events):
            raise ValueError("EVENT_COUNT_OR_DUPLICATE")
        grouped=defaultdict(set)
        for m,s,d,t in events:
            grouped[(m,s)].add(d)
        self.event_dates={k:sorted(v) for k,v in grouped.items()}
        self.starts={}
        self.last={}
        self.feature_stats={m:Counter({"features":0,"candidate_in_contiguous_history":0,
                                      "candidate_on_signal_day":0,"candidate_in_last_240_sessions":0}) for m in BASELINE}
        self.overlap={m:{str(h):Counter({k:0 for k in BUCKETS}) for h in HORIZONS} for m in BASELINE}
        self.nonreference_events=sum(d not in self.index for m,s,d,t in events)
    def price(self,row):
        super().price(row)
        m,s,d,_=row
        k=(m,s)
        i=self.index[d]
        if self.last.get(k,-2)!=i-1:
            self.starts.setdefault(k,[]).append(i)
        self.last[k]=i
    def feature(self,row):
        m,s,d,_=row
        k=(m,s)
        i=self.index[d]
        before={h:self.stats[m][str(h)]["complete_raw_path"] for h in HORIZONS}
        super().feature(row)
        dates=self.event_dates.get(k,[])
        starts=self.starts[k]
        start=starts[bisect_right(starts,i)-1]
        hist=self.feature_stats[m]
        hist["features"]+=1
        # Includes all dates since segment start, as recursive indicators may retain
        # memory beyond the mandatory 240-session warmup.
        hist["candidate_in_contiguous_history"]+=int(bisect_right(dates,d)>bisect_left(dates,self.calendar[start]))
        hist["candidate_in_last_240_sessions"]+=int(bisect_right(dates,d)>bisect_left(dates,self.calendar[i-239]))
        hist["candidate_on_signal_day"]+=int(d in dates)
        for h in HORIZONS:
            if self.stats[m][str(h)]["complete_raw_path"]==before[h]:
                continue
            entry,exit_day=self.calendar[i+1],self.calendar[i+h]
            e=entry in dates
            a=bisect_right(dates,exit_day)>bisect_right(dates,entry)
            bucket="entry_and_after_entry" if e and a else "entry_only" if e else "after_entry_only" if a else "no_observed_candidate"
            self.overlap[m][str(h)][bucket]+=1
    def report(self,expected):
        out=super().report(expected)
        for m,n in expected.items():
            if self.feature_stats[m]["features"]!=n:
                raise ValueError("FEATURE_OVERLAP_COUNT")
            for h in HORIZONS:
                if sum(self.overlap[m][str(h)].values())!=self.stats[m][str(h)]["complete_raw_path"]:
                    raise ValueError("PATH_OVERLAP_COUNT")
        return {**out,"feature_history_overlap":self.feature_stats,"complete_path_action_overlap":self.overlap,
                "candidate_events":len(self.events),
                "candidate_events_outside_snapshot_roster":sum((m,s) not in self.bars for m,s,d,t in self.events),
                "candidate_events_without_reference_session":self.nonreference_events,
                "candidate_events_without_observed_bar":sum(self.index.get(d,-1) not in self.bars.get((m,s),{}) for m,s,d,t in self.events),
                "candidate_identity_sha256":hashlib.sha256(enc(sorted(self.events))).hexdigest()}

def run(root,calendar,key):
    events=[]
    source=audit(root,on_events=events.extend)
    if dict(Counter(m for m,s,d,t in events))!=EXPECTED_EVENTS or source["candidate_market_issuer_dates"]!=3724:
        raise ValueError("OWNER_ACTION_BASELINE_CHANGED")
    acc=Overlap(calendar,events)
    result=analyze(root/NAME,root/OUTPUT,key,calendar,BASELINE,SNAPSHOT_HASH,EXPECTED,FACTOR_HASH,acc=acc)
    if result["raw_path_rational_digest"]!=EXPECTED_PATH_HASHES:
        raise ValueError("OWNER_PATH_DIGEST_CHANGED")
    return {**result,"status":"OBSERVED_ACTION_PATH_OVERLAP_COMPLETE",
            "reference_sha256":EXPECTED_HASH,"no_observed_candidate_is_not_action_free":True,
            "entry_day_is_not_proof_of_cash_entitlement":True,
            "feature_history_includes_full_contiguous_segment":True,
            "calendar_date_interval_includes_nonreference_events":True,
            "future_action_flags_not_model_features":True,
            "event_amounts_not_used":True,"historical_announcement_vintage_verified":False}

if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--root",type=Path,required=True)
    p.add_argument("--calendar-supplement",type=Path,required=True)
    p.add_argument("--vault",type=Path,required=True)
    a=p.parse_args()
    from scripts.twse_archive_key_vault import load_archive_key_hex
    calendar=load_frozen_calendar(a.root,a.calendar_supplement)
    key=load_archive_key_hex(a.vault)
    try:
        print(json.dumps(run(a.root,calendar,key),indent=2,allow_nan=False))
    finally:
        del key
