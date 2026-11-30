"""Offline raw-price path readiness, never approved total-return or execution labels."""
import argparse
from collections import Counter
from fractions import Fraction
import hashlib
import json
from pathlib import Path
from scripts.v51_research_snapshot import verify,NAME,BASELINE,enc
from scripts.v51_technical_research import SNAPSHOT_HASH
from scripts.v51_raw_factor_snapshot import readback,OUTPUT,EXPECTED
from scripts.v51_issuer_depth import load_frozen_calendar,EXPECTED_HASH

FACTOR_HASH="5667c848bc2360122d751f531b9a20bfbfec805d91e2f87f4e9df92c847a8cfa"
HORIZONS=(5,20)
REASONS=("complete_raw_path","right_censored","missing_future_session","nonpositive_future_volume")

class Paths:
    def __init__(self,calendar):
        if not calendar or calendar!=sorted(set(calendar)) or len(calendar)>3000:
            raise ValueError("CALENDAR")
        self.calendar=calendar
        self.index={d:i for i,d in enumerate(calendar)}
        self.bars={}
        self.counts=Counter()
        self.signals=Counter()
        self.stats={m:{str(h):Counter({k:0 for k in REASONS}) for h in HORIZONS} for m in BASELINE}
        self.hashes={h:hashlib.sha256() for h in HORIZONS}
        self.complete_by_year={m:{str(h):Counter() for h in HORIZONS} for m in BASELINE}
    def price(self,row):
        m,s,d,sig=row
        i=self.index[d]
        o,hi,lo,c,v=map(int,sig.split(","))
        series=self.bars.setdefault((m,s),{})
        if i in series:
            raise ValueError("PRICE_DUPLICATE")
        # Store only the minimal fields needed for hypothetical raw path returns.
        series[i]=(o,c,v)
        self.counts[m]+=1
    def feature(self,row):
        m,s,d,_=row
        i=self.index[d]
        series=self.bars.get((m,s),{})
        if any(j not in series for j in range(i-239,i+1)):
            raise ValueError("FEATURE_WARMUP_MISMATCH")
        self.signals[m]+=1
        for h in HORIZONS:
            bucket=self.stats[m][str(h)]
            # t+1 open to t+h close, inclusive h market sessions.
            if i+h>=len(self.calendar):
                bucket["right_censored"]+=1
                continue
            window=[series.get(j) for j in range(i+1,i+h+1)]
            if any(x is None for x in window):
                bucket["missing_future_session"]+=1
                continue
            if any(x[2]<=0 for x in window):
                bucket["nonpositive_future_volume"]+=1
                continue
            gross=Fraction(window[-1][1],window[0][0])-1
            bucket["complete_raw_path"]+=1
            self.complete_by_year[m][str(h)][d[:4]]+=1
            self.hashes[h].update(enc([m,s,d,self.calendar[i+1],self.calendar[i+h],
                                       gross.numerator,gross.denominator])+b"\n")
    def report(self,expected):
        if dict(self.signals)!=expected:
            raise ValueError("FEATURE_COUNT")
        for m,n in expected.items():
            for h in HORIZONS:
                if sum(self.stats[m][str(h)].values())!=n:
                    raise ValueError("PATH_CONSERVATION")
        return {"markets":self.stats,"complete_paths_by_signal_year":self.complete_by_year,
                "raw_path_rational_digest":{str(h):v.hexdigest() for h,v in self.hashes.items()}}

def analyze(price_path,factor_path,key,calendar,price_counts,price_hash,factor_counts,factor_hash,*,acc=None):
    if acc is None:
        acc=Paths(calendar)
    if acc.calendar!=calendar:
        raise ValueError('ACCUMULATOR_CALENDAR')
    p=verify(price_path,key,calendar,price_counts,on_row=acc.price)
    if p["rows_sha256"]!=price_hash or dict(acc.counts)!=price_counts:
        raise ValueError("PINNED_PRICE_MISMATCH")
    f=readback(factor_path,key,calendar,price_hash,factor_counts,on_row=acc.feature)
    if f["vectors_sha256"]!=factor_hash:
        raise ValueError("PINNED_FEATURE_MISMATCH")
    return {"status":"RAW_LABEL_PATH_READINESS_COMPLETE",**acc.report(factor_counts),
            "price_sha256":price_hash,"factor_sha256":factor_hash,"horizons":HORIZONS,
            "entry_rule":"NEXT_REFERENCE_SESSION_OPEN","exit_rule":"HORIZON_REFERENCE_SESSION_CLOSE",
            "feature_cohort_not_filtered_by_future_outcome":True,
            "right_censored_takes_priority_over_missing_path":True,
            "raw_price_only":True,"corporate_action_coverage_verified":False,
            "execution_feasibility_verified":False,"fees_not_applied":True,
            "point_in_time_verified":False,"approved_training_rows":0,
            "approved_execution_rows":0,"approved_total_return_rows":0,
            "model_release":"BLOCKED","production_neon_writes":0,"line_messages_sent":0,"http_requests":0}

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
        result=analyze(a.root/NAME,a.root/OUTPUT,key,calendar,BASELINE,SNAPSHOT_HASH,EXPECTED,FACTOR_HASH)
        print(json.dumps({**result,"reference_sha256":EXPECTED_HASH},indent=2,allow_nan=False))
    finally:
        del key
