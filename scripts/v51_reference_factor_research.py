"""Reference-price adjustment scenario, not economic returns or PIT evidence."""
import argparse
from bisect import bisect_left
from collections import Counter,defaultdict
from fractions import Fraction
import hashlib
import json
import math
from pathlib import Path
from scripts.v51_expanded_cash_evidence import frozen_events,collect_expanded,FINAL_HASH
from scripts.v51_cash_action_evidence import number,PREV,REF
from scripts.v51_action_receipt_review import norm
from scripts.v51_research_snapshot import verify,NAME,BASELINE,enc
from scripts.v51_raw_factor_snapshot import vectors,EXPECTED
from scripts.v51_technical_research import SNAPSHOT_HASH
from scripts.v51_issuer_depth import load_frozen_calendar,EXPECTED_HASH

# Exact source-labelled reference prices only. Never treat a difference as cash.
PREVIOUS=PREV+("前收盤價","除權前收盤價")
# The opening auction basis is a separate economic field, not a synonym.
REFERENCE=REF
OPENING_BASIS=("開始交易基準價","開盤競價基準","開盤競價基準價")

def numeric_alias(row,aliases):
    values=[number(v) for k,v in row.items() if norm(k) in aliases]
    if not values:
        return None,"missing"
    if any(v is None or v<=0 for v in values):
        return None,"invalid"
    if len(set(values))!=1:
        return None,"conflicting_aliases"
    return values[0],"unique_numeric_value"

def reference(row,*,diagnostics=None):
    prev,ps=numeric_alias(row,PREVIOUS)
    ref,rs=numeric_alias(row,REFERENCE)
    basis,bs=numeric_alias(row,OPENING_BASIS)
    if diagnostics is not None:
        diagnostics["previous_"+ps]+=1
        diagnostics["reference_"+rs]+=1
        diagnostics["opening_basis_"+bs]+=1
        if ref is not None and basis is not None:
            diagnostics["reference_and_opening_basis_differ" if ref!=basis else
                        "reference_and_opening_basis_equal"]+=1
    # No fallback to opening basis and no inference of dividend amounts.
    # Preserve a missing/conflicting tuple so a duplicate valid receipt
    # cannot silently override it.
    return prev,ref

class Scenario:
    def __init__(self,calendar,events,values,*,on_pair=None):
        self.on_pair=on_pair
        if not calendar or calendar!=sorted(set(calendar)):
            raise ValueError("CALENDAR")
        self.calendar=calendar
        self.index={d:i for i,d in enumerate(calendar)}
        self.events=defaultdict(list)
        self.values=values
        self.stats={m:Counter() for m in BASELINE}
        self.sha=hashlib.sha256()
        self.factor_sha=hashlib.sha256()
        self.raw_sha=hashlib.sha256()
        self.previous=None
        self.prior_close=None
        self.scale=Fraction(1)
        self.raw=[]
        self.adjusted=[]
        self.applied=False
        self.seen=set()
        self.transition=Counter()
        for e in events:
            if e[2] not in self.index:
                self.transition["outside_reference_calendar"]+=1
                i=bisect_left(calendar,e[2])
                if i==len(calendar):
                    continue
                day=calendar[i]
            else:
                day=e[2]
            self.events[(e[0],e[1],day)].append(e)

    def flush(self):
        if not self.raw:
            return
        m=self.raw[0]["market"]
        self.stats[m]["segments"]+=1
        from itertools import zip_longest
        for raw,adjusted in zip_longest(vectors(self.raw),vectors(self.adjusted)):
            if raw is None or adjusted is None or raw[:3]!=adjusted[:3]:
                raise ValueError("VECTOR_PAIR")
            self.stats[m]["paired_vectors"]+=1
            self.stats[m]["changed_vectors"]+=int(raw[3]!=adjusted[3])
            self.stats[m]["latest_paired_vectors"]+=int(raw[2]==self.calendar[-1])
            self.raw_sha.update(enc(raw)+b"\n")
            self.factor_sha.update(enc(adjusted)+b"\n")
            if self.on_pair is not None:
                self.on_pair(raw,adjusted)
        self.raw.clear()
        self.adjusted.clear()
        self.scale=Fraction(1)

    def consume(self,row):
        m,s,d,sig=row
        k=(m,s,d)
        if self.previous is not None and k<=self.previous:
            raise ValueError("ORDER")
        same=self.previous is not None and k[:2]==self.previous[:2]
        adjacent=same and self.index[d]==self.index[self.previous[2]]+1
        o,h,l,c,v=map(int,sig.split(","))
        if not adjacent:
            self.flush()
            if same:
                self.stats[m]["gap_resets"]+=1
        events=self.events.get(k,[])
        if events:
            self.seen.update(events)
            bucket="unresolved_event_reset"
            if adjacent and len(events)==1 and events[0][2]==d and events[0][3]!="CAPITAL_REDUCTION":
                e=events[0]
                value=self.values.get(e,set())
                if len(value)==1:
                    prev,ref=next(iter(value))
                    if prev is not None and ref is not None and min(prev,ref)>0 and Fraction(prev)==self.prior_close:
                        self.scale*=Fraction(prev)/Fraction(ref)
                        bucket="reference_transition_applied"
                        self.sha.update(enc([list(e),str(prev),str(ref)])+b"\n")
            self.transition[bucket]+=len(events)
            self.stats[m][bucket]+=1
            if bucket!="reference_transition_applied":
                self.flush()
        raw={"market":m,"stock_id":s,"trade_date":d,"open":o/10000,"high":h/10000,
             "low":l/10000,"close":c/10000,"volume":v}
        adjusted={**raw,**{name:float(Fraction(value,10000)*self.scale)
                           for name,value in zip(("open","high","low","close"),(o,h,l,c))}}
        if any(not math.isfinite(adjusted[x]) or adjusted[x]<=0 for x in ("open","high","low","close")):
            raise ValueError("ADJUSTED_PRICE")
        self.raw.append(raw)
        self.adjusted.append(adjusted)
        self.previous=k
        self.prior_close=Fraction(c,10000)
        self.stats[m]["input_rows"]+=1

def run(root,calendar,key,*,on_pair=None):
    events,_=frozen_events(root,calendar)
    values=defaultdict(set)
    shapes=defaultdict(Counter)
    field_diagnostics=defaultdict(Counter)
    def receive(e,row):
        if e not in events:
            raise ValueError("ROW_OUTSIDE_UNION")
        shapes[(e[0],e[3])][",".join(sorted(row))]+=1
        if e[3]!="CAPITAL_REDUCTION":
            values[e].add(reference(row,diagnostics=field_diagnostics[e[0]]))
    candidates,proof=collect_expanded(root,events,on_action_row=receive)
    if len(candidates)!=6729 or proof["cross_receipt_cash_economics_disagreement"]!=0:
        raise ValueError("PINNED_CASH_BASE")
    acc=Scenario(calendar,events,values,on_pair=on_pair)
    footer=verify(root/NAME,key,calendar,BASELINE,on_row=acc.consume)
    if footer["rows_sha256"]!=SNAPSHOT_HASH:
        raise ValueError("PRICE_DIGEST")
    acc.flush()
    for m in BASELINE:
        if acc.stats[m]["input_rows"]!=BASELINE[m] or acc.stats[m]["paired_vectors"]>EXPECTED[m]:
            raise ValueError("FACTOR_CONSERVATION")
    return {"status":"REFERENCE_PRICE_FACTOR_SCENARIO_COMPLETE","markets":acc.stats,
        "event_count":len(events),"event_sha256":FINAL_HASH,
        "reference_tuple_identities":len(values),"positive_unique_reference_pairs":sum(
            len(v)==1 and all(x is not None and x>0 for x in next(iter(v))) for v in values.values()),
        "reference_tuple_conflicts":sum(len(v)>1 for v in values.values()),
        "reference_field_diagnostics":dict(field_diagnostics),
        "opening_basis_never_substituted_for_reference":True,
        "ambiguous_numeric_aliases_quarantined":True,
        "candidate_events_without_processed_bar":len(events-acc.seen),
        "transition_diagnostics":acc.transition,"applied_reference_sha256":acc.sha.hexdigest(),
        "paired_raw_vector_sha256":acc.raw_sha.hexdigest(),"reference_scenario_vector_sha256":acc.factor_sha.hexdigest(),
        "source_field_shapes":[{"market":m,"type":t,"shapes":dict(c)} for (m,t),c in sorted(shapes.items())],
        "price_sha256":SNAPSHOT_HASH,"calendar_sha256":EXPECTED_HASH,
        "forward_scale_uses_only_current_or_earlier_event_dates":True,
        "unknown_events_and_gaps_reset_warmup":True,"same_segment_raw_comparator":True,
        "capital_reduction_not_adjusted":True,"stored_volume_unchanged":True,
        "reference_factor_not_cash_dividend":True,"no_observed_event_not_action_free":True,
        "retrospective_source_not_point_in_time_verified":True,"corporate_action_coverage_verified":False,
        "approved_training_rows":0,"approved_total_return_rows":0,"production_neon_writes":0,
        "line_messages_sent":0,"http_requests":0,"model_release":"BLOCKED"}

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
        print(json.dumps(run(a.root,calendar,key),indent=2,ensure_ascii=True,allow_nan=False))
    finally:
        del key
