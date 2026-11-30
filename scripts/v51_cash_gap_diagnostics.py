"""Independent mismatch magnitude and receipt-window diagnostics, no new approval."""
import argparse
from collections import Counter,defaultdict
from datetime import date
from decimal import Decimal
import hashlib
import json
from pathlib import Path
from scripts.v51_cash_action_evidence import collect,reconcile,EVENT_HASH
from scripts.v51_cash_return_scenario import WITNESS_HASH
from scripts.v51_action_receipt_review import audit
from scripts.v51_research_snapshot import verify,NAME,BASELINE,enc
from scripts.v51_technical_research import SNAPSHOT_HASH
from scripts.v51_issuer_depth import load_frozen_calendar,EXPECTED_HASH

EXPECTED_CANDIDATES={"twse":749,"tpex":2245}
EXPECTED_MISMATCH=590
LIMITS=tuple(Decimal(s) for s in ("0.0001","0.001","0.01","0.05","0.1","0.5","1","5"))

def magnitude(x):
    for n in LIMITS:
        if abs(x)<=n:
            return "le_"+str(n)
    return "gt_5"

def period_report(calendar,records):
    days=[date.fromisoformat(d) for d in calendar]
    output={}
    for m in BASELINE:
        output[m]={}
        for kind in ("ex","reduction"):
            rows=[r for r in records if r[:2]==(m,kind)]
            status=Counter()
            by_year=defaultdict(Counter)
            missing=[]
            for d in days:
                flags={state for _,_,a,b,state in rows if a<=d<=b}
                bucket=("parsed_in_period" if "parsed_in_period" in flags else
                        "requested_but_not_cleanly_parsed" if flags else "not_in_requested_window")
                status[bucket]+=1
                by_year[str(d.year)][bucket]+=1
                if bucket=="not_in_requested_window":
                    missing.append(d.isoformat())
            if sum(status.values())!=len(days):
                raise ValueError("WINDOW_CONSERVATION")
            output[m][kind]={"reference_session_counts":dict(status),
                "by_year":{y:dict(c) for y,c in sorted(by_year.items())},
                "first_unrequested_reference_session":missing[0] if missing else None,
                "last_unrequested_reference_session":missing[-1] if missing else None,
                "receipt_status_counts":dict(Counter(r[-1] for r in rows))}
    return output

def mismatch_report(candidates,calendar,read_prices):
    idx={d:i for i,d in enumerate(calendar)}
    required=set()
    mismatches=[]
    for k,values in sorted(candidates.items()):
        if len(values)!=1:
            continue
        cash,prev,ref,bonus,rights=next(iter(values))
        if cash is None or cash<=0 or prev is None or ref is None or min(prev,ref)<=0 or bonus!=0 or rights!=0:
            continue
        delta=prev-ref-cash
        if not delta:
            continue
        mismatches.append((k,cash,prev,ref,delta))
        m,s,d,_=k
        i=idx.get(d)
        if i is not None and i>0:
            required.update(((m,s,d),(m,s,calendar[i-1])))
    observed={}
    def reader(cb):
        def both(row):
            cb(row)
            m,s,d,sig=row
            if (m,s,d) in required:
                observed[(m,s,d)]=Decimal(sig.split(",")[3])/10000
        return read_prices(both)
    proof=reconcile(candidates,calendar,reader)
    stats={}
    h=hashlib.sha256()
    for k,cash,prev,ref,delta in mismatches:
        m,s,d,_=k
        r=stats.setdefault(m,{"magnitude":Counter(),"direction":Counter(),"price_evidence":Counter(),
                              "magnitude_with_matching_prior_and_event_bar":Counter()})
        mag=magnitude(delta)
        r["magnitude"][mag]+=1
        r["direction"]["reference_difference_above_cash" if delta>0 else "reference_difference_below_cash"]+=1
        i=idx.get(d)
        if i is None or i==0 or (m,s,d) not in observed or (m,s,calendar[i-1]) not in observed:
            bucket="missing_prior_or_event_bar"
        elif observed[(m,s,calendar[i-1])]!=prev:
            bucket="prior_close_differs"
        else:
            bucket="prior_matches_and_event_bar_present"
            r["magnitude_with_matching_prior_and_event_bar"][mag]+=1
        r["price_evidence"][bucket]+=1
        h.update(enc([list(k),format(cash,"f"),format(prev,"f"),format(ref,"f"),format(delta,"f"),bucket])+b"\n")
    for m in BASELINE:
        n=proof["markets"][m]["reference_cash_arithmetic_differs"]
        r=stats.get(m)
        if (sum(r["magnitude"].values()) if r else 0)!=n:
            raise ValueError("MISMATCH_CONSERVATION")
        if r and (sum(r["direction"].values())!=n or sum(r["price_evidence"].values())!=n):
            raise ValueError("MISMATCH_CONSERVATION")
    return {"mismatch_count":len(mismatches),"mismatch_markets":stats,
            "mismatch_sha256":h.hexdigest(),"strict_cash_proof":proof}

def run(root,calendar,key):
    ids=[]
    audit(root,on_events=ids.extend)
    if hashlib.sha256(enc(sorted(ids))).hexdigest()!=EVENT_HASH:
        raise ValueError("PINNED_EVENT_IDENTITY")
    records=[]
    candidates,receipts=collect(root,on_period=lambda *r:records.append(r))
    if not set(candidates)<=set(ids) or dict(Counter(k[0] for k in candidates))!=EXPECTED_CANDIDATES:
        raise ValueError("PINNED_CASH_CANDIDATES")
    result=mismatch_report(candidates,calendar,lambda cb:verify(root/NAME,key,calendar,BASELINE,on_row=cb))
    proof=result["strict_cash_proof"]
    if (proof["price_footer"]["rows_sha256"]!=SNAPSHOT_HASH or proof["strict_cash_witness_sha256"]!=WITNESS_HASH
        or result["mismatch_count"]!=EXPECTED_MISMATCH or len(records)!=102):
        raise ValueError("PINNED_BASELINE")
    return {"status":"CASH_GAP_DIAGNOSTICS_COMPLETE",**result,**receipts,
            "requested_reference_session_windows":period_report(calendar,records),
            "magnitude_buckets_are_absolute_currency_difference_not_tick_rules":True,
            "small_discrepancy_does_not_prove_rounding":True,
            "parsed_receipt_window_does_not_prove_complete_events":True,
            "additional_strict_witnesses_approved":0,"approved_total_return_rows":0,
            "approved_training_rows":0,"corporate_action_coverage_verified":False,
            "reference_sha256":EXPECTED_HASH,"production_neon_writes":0,"line_messages_sent":0,
            "http_requests":0,"model_release":"BLOCKED"}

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
