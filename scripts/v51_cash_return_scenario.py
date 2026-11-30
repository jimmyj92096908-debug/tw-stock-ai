"""Hypothetical cash accrual on observed strict witnesses, not total-return labels."""
import argparse
from bisect import bisect_left,bisect_right
from collections import Counter,defaultdict
from fractions import Fraction
import hashlib
import json
from pathlib import Path
from scripts.v51_cash_action_evidence import collect,reconcile,EVENT_HASH
from scripts.v51_action_receipt_review import audit
from scripts.v51_raw_label_readiness import Paths,analyze,HORIZONS,FACTOR_HASH
from scripts.v51_action_path_overlap import EXPECTED_PATH_HASHES
from scripts.v51_research_snapshot import verify,NAME,BASELINE,enc
from scripts.v51_raw_factor_snapshot import OUTPUT,EXPECTED
from scripts.v51_technical_research import SNAPSHOT_HASH
from scripts.v51_issuer_depth import load_frozen_calendar,EXPECTED_HASH

WITNESS_HASH="e0cd59ea3277ec92a5fa64e2b66a3df53f26db0dd21abf164806f709e111601c"
CASH_TYPE="CASH_DIVIDEND_CANDIDATE"
BUCKETS=("no_observed_event","entry_day_event_excluded","unresolved_holding_event","strict_cash_scenario")

class CashPaths(Paths):
    def __init__(self,calendar,events,witnesses):
        super().__init__(calendar)
        if len(set(events))!=len(events):
            raise ValueError("DUPLICATE_EVENT")
        groups=defaultdict(list)
        for m,s,d,t in events:
            groups[(m,s)].append((d,t))
        self.events={k:sorted(v) for k,v in groups.items()}
        self.dates={k:[d for d,t in v] for k,v in self.events.items()}
        self.cash={}
        event_set=set(events)
        for m,s,d,c,prev,ref in witnesses:
            k=(m,s,d,CASH_TYPE)
            amount=Fraction(c)
            if k not in event_set or k in self.cash or amount<=0 or Fraction(prev)-Fraction(ref)!=amount:
                raise ValueError("CASH_WITNESS")
            self.cash[k]=amount
        self.used={h:set() for h in HORIZONS}
        self.scenario={m:{str(h):Counter({k:0 for k in BUCKETS}) for h in HORIZONS} for m in BASELINE}
        self.hash={h:hashlib.sha256() for h in HORIZONS}
        self.delta_ppm={m:{str(h):0 for h in HORIZONS} for m in BASELINE}

    def feature(self,row):
        m,s,d,_=row
        k=(m,s)
        i=self.index[d]
        before={h:self.stats[m][str(h)]["complete_raw_path"] for h in HORIZONS}
        super().feature(row)
        dates=self.dates.get(k,[])
        events=self.events.get(k,[])
        for h in HORIZONS:
            if self.stats[m][str(h)]["complete_raw_path"]==before[h]:
                continue
            entry,end=self.calendar[i+1],self.calendar[i+h]
            selected=events[bisect_left(dates,entry):bisect_right(dates,end)]
            c=self.scenario[m][str(h)]
            if not selected:
                c["no_observed_event"]+=1
                continue
            if selected[0][0]==entry:
                c["entry_day_event_excluded"]+=1
                continue
            keys=[(m,s,day,t) for day,t in selected]
            if any(x not in self.cash for x in keys) or len({x[2] for x in keys})!=len(keys):
                c["unresolved_holding_event"]+=1
                continue
            amount=sum((self.cash[x] for x in keys),Fraction(0))
            series=self.bars[k]
            entry_price=Fraction(series[i+1][0],10000)
            exit_price=Fraction(series[i+h][1],10000)
            raw=exit_price/entry_price-1
            delta=amount/entry_price
            scenario=raw+delta
            c["strict_cash_scenario"]+=1
            self.used[h].update(keys)
            self.delta_ppm[m][str(h)]+=round(delta*1_000_000)
            self.hash[h].update(enc([m,s,d,h,raw.numerator,raw.denominator,
                                     scenario.numerator,scenario.denominator])+b"\n")

    def report(self,expected):
        result=super().report(expected)
        means={}
        for m in expected:
            means[m]={}
            for h in HORIZONS:
                c=self.scenario[m][str(h)]
                if sum(c.values())!=self.stats[m][str(h)]["complete_raw_path"]:
                    raise ValueError("SCENARIO_CONSERVATION")
                n=c["strict_cash_scenario"]
                means[m][str(h)]=self.delta_ppm[m][str(h)]/n/10000 if n else None
        return {**result,"cash_scenario_counts":self.scenario,
                "mean_scenario_increment_percentage_points_rounded_per_path_ppm":means,
                "distinct_witnesses_used":{str(h):len(v) for h,v in self.used.items()},
                "scenario_rational_sha256":{str(h):v.hexdigest() for h,v in self.hash.items()}}

def run(root,calendar,key):
    events=[]
    audit(root,on_events=events.extend)
    if hashlib.sha256(enc(sorted(events))).hexdigest()!=EVENT_HASH:
        raise ValueError("EVENT_IDENTITY")
    candidates,_=collect(root)
    if not set(candidates)<=set(events):
        raise ValueError("CANDIDATE_IDENTITY")
    witnesses=[]
    proof=reconcile(candidates,calendar,lambda cb:verify(root/NAME,key,calendar,BASELINE,on_row=cb),on_witnesses=witnesses.extend)
    if (proof["price_footer"]["rows_sha256"]!=SNAPSHOT_HASH or
        proof["strict_cash_witness_sha256"]!=WITNESS_HASH or len(witnesses)!=1144):
        raise ValueError("PINNED_CASH_WITNESS")
    acc=CashPaths(calendar,events,witnesses)
    out=analyze(root/NAME,root/OUTPUT,key,calendar,BASELINE,SNAPSHOT_HASH,EXPECTED,FACTOR_HASH,acc=acc)
    if out["raw_path_rational_digest"]!=EXPECTED_PATH_HASHES:
        raise ValueError("PINNED_RAW_PATH")
    return {**out,"status":"OBSERVED_STRICT_CASH_SCENARIO_COMPLETE","strict_cash_witness_sha256":WITNESS_HASH,
            "event_identity_sha256":EVENT_HASH,"reference_sha256":EXPECTED_HASH,
            "cash_scenario_only":True,"raw_price_only":False,"cash_accrual_not_payment_date":True,
            "entry_day_events_excluded":True,"no_observed_event_not_action_free":True,
            "no_dividend_reinvestment":True,"cash_entitlement_verified":False,
            "dividend_taxes_not_applied":True,"historical_announcement_vintage_verified":False,
            "original_features_unchanged":True,"approved_total_return_rows":0,"approved_training_rows":0,
            "model_release":"BLOCKED"}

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
