"""Exact-key overlap diagnostics of the accepted 15-factor and V90 panels.
No training or ranking on the historically unverified additional factors.
"""
import argparse
from collections import Counter, defaultdict
from datetime import datetime
from decimal import Decimal
import hashlib
import hmac
import json
from pathlib import Path
import numpy as np
from scripts import v90_lagged_credit_research as v90
from scripts.v51_expanded_chip_fixed_research import Panel,TOTAL,FEATURE_SHA
from scripts.v51_expanded_chip_join import run as join_run
from scripts.v78_individual_factor_diagnostics import NAMES
from scripts.v51_continuation_seed import _is_reparse,secret_from_key
from scripts.v51_next_lagged_chip import MAX_STATE,open_state
from scripts.v67_validation_research_bounds import require

PARENT="v90-lagged-20261203-134950-610"
V89_SHA="ecdf1d5cea3823a02a4ed15df3f16918bfc33f4c526d9e4a5c1a93e64a1ca65b"
EXPECTED_NUMERIC=(60997,60997,61510,61497,45747,62871,62871,62871,62922)
FIELDS=tuple(NAMES)+tuple(v90.FIELDS)

def validate_rows(rows,roster):
    out={}
    counts=Counter()
    previous=None
    for row in rows:
        m,s=row["market"],row["stock_id"]
        k=m,s
        require(roster.get(s)==m and m in ("twse","tpex") and s not in ("1589","1808")
                and (previous is None or previous<k),"V90_ROW_IDENTITY")
        previous=k
        values=row["values"]
        require(len(values)==9 and any(x is not None for x in values),"V90_VECTOR")
        require(all(x is None or isinstance(x,str) and Decimal(x).is_finite() for x in values),"V90_VALUE")
        out[k]=tuple(values)
        for name,x in zip(v90.FIELDS,values,strict=True):
            counts[name]+=int(x is not None)
    return out,dict(counts)

def load_candidates(root,calendar,secret,roster):
    folder=root/PARENT
    require(folder.is_dir() and not _is_reparse(folder),"PARENT_DIRECTORY")
    raw=v90.V88.v85.safe_read(folder/"report.json",2*1024**2)
    report=json.loads(raw)
    require(report["status"]=="V90_LAGGED_CREDIT_RESEARCH_COMPLETE"
            and report["v89_report_sha256"]==V89_SHA
            and report["v89_complete_dates_replayed"]==53
            and report["v89_source_receipts_replayed"]==212
            and report["hypothetical_signal_dates"]==52
            and report["lagged_candidate_stock_days"]==63417
            and report["lagged_all_nine_stock_days"]==45552
            and report["output_archive_bytes"]==10318455
            and report["observed_timing"]=={"source_receipts_by_cutoff":0,"source_receipts_checked":208,"all_four_by_cutoff_dates":0}
            and report["approved_training_rows"]==0 and report["model_release"]=="BLOCKED"
            and report["trade_authorized"] is False,"V90_PARENT_SCOPE")
    parent_folder,quality,quality_sha=v90.parent_report(root,calendar)
    require(quality_sha==V89_SHA,"V89_PARENT_PIN")
    quality_by_date={r["date"]:r for r in quality["daily"]}
    next_day=dict(zip(calendar,calendar[1:]))
    key=hmac.digest(secret,b"V90 lagged credit research v1","sha256")
    result={}
    total=Counter()
    size=0
    dates=[]
    for entry in report["daily"]:
        d,s=entry["source_date"],entry["signal_date"]
        dates.append(d)
        require(d in quality_by_date and s==next_day.get(d),"LAG_DATE")
        if s is None:
            require(d==calendar[-1] and entry["status"]=="NO_NEXT_REFERENCE_SESSION","LAST_SESSION")
            continue
        require(s not in result and entry["status"]=="HYPOTHETICAL_LAG1_CANDIDATES","SIGNAL_IDENTITY")
        payload_raw=v90.V88.v85.safe_read(folder/(d+".v51seed"),MAX_STATE+100)
        require(len(payload_raw)==entry["bytes"] and hashlib.sha256(payload_raw).hexdigest()==entry["archive_sha256"],"V90_ARCHIVE_PIN")
        obj=open_state(payload_raw,key)
        require(obj["schema"]=="V90_LAGGED_CREDIT_RESEARCH_V1" and obj["research_only"] is True
                and obj["source_date"]==d and obj["hypothetical_signal_date"]==s
                and obj["fields"]==list(v90.FIELDS) and obj["approved_training_rows"]==0
                and obj["historical_publication_time_verified"] is False
                and obj["target_date_roster_verified"] is False
                and obj["source_receipts"]==quality_by_date[d]["sources"]
                and obj["past_reference_checked"]==quality_by_date[d]["previous_reference_checked"]
                and entry["previous_reference_checked"]==obj["past_reference_checked"],"V90_ARCHIVE_SCOPE")
        cutoff=datetime.fromisoformat(obj["assumed_signal_cutoff"])
        require(cutoff.isoformat()==s+"T13:30:00+08:00","SIGNAL_CUTOFF")
        receipts=obj["source_receipts"]
        require(set(receipts)=={"twse/credit","twse/sbl","tpex/credit","tpex/sbl"}
                and obj["source_receipts_observed_by_cutoff"]=={k:False for k in receipts}
                and all(not v90.stamp_before(x["captured_at_utc"],cutoff) for x in receipts.values())
                and entry["actual_source_receipts_observed_by_cutoff"]==0,"ACTUAL_TIME_GATE")
        rows,counts=validate_rows(obj["rows"],roster)
        require(counts==entry["numeric_counts"],"V90_COUNT_PARITY")
        total.update(counts)
        result[s]=rows
        size+=len(payload_raw)
    require(dates==sorted(quality_by_date) and len(result)==52 and size==10318455
            and sum(map(len,result.values()))==63417
            and sum(all(x is not None for x in v) for rows in result.values() for v in rows.values())==45552
            and tuple(total[f] for f in v90.FIELDS)==EXPECTED_NUMERIC
            and dict(total)==report["lagged_numeric_counts"],"V90_CONSERVATION")
    return result,hashlib.sha256(raw).hexdigest()

class Overlap:
    def __init__(self,calendar,candidates):
        self.panel=Panel(calendar)
        self.candidates=candidates
        self.groups=defaultdict(Counter)
        self.matched=set()
        self.sha=hashlib.sha256()
    def receive(self,m,s,d,source,x,y):
        self.panel.receive(m,s,d,source,x,y)
        g=self.groups[d,m]
        g["base15"]+=1
        if d not in self.candidates:
            return
        values=self.candidates[d].get((m,s))
        if values is None:
            return
        k=d,m,s
        require(k not in self.matched,"DUPLICATE_JOIN")
        self.matched.add(k)
        g["joined_any"]+=1
        for f,val in zip(v90.FIELDS,values,strict=True):
            g["numeric/"+f]+=int(val is not None)
        if all(v is not None for v in values):
            g["complete24"]+=1
            for h,value in zip((5,20),y,strict=True):
                g["finite_raw_label_"+str(h)]+=int(np.isfinite(value))
            line=json.dumps([m,s,d,source,np.asarray(x,float).tolist(),list(values)],
                            separators=(",",":"),allow_nan=False)
            self.sha.update((line+"\n").encode())
    def finish(self,proof):
        days,meta=self.panel.finish(proof)
        require(meta["research_rows"]==TOTAL and meta["keyed_feature_sha256"]==FEATURE_SHA
                and meta["small_cohort_excluded_rows"]==0,"BASE_PANEL_SCOPE")
        return summarize(self.groups,self.candidates),meta

def summarize(groups,candidates):
    daily=[]
    for d in sorted(set(d for d,m in groups)|set(candidates)):
        for m in ("twse","tpex"):
            g=groups.get((d,m),Counter()).copy()
            rows=[v for (market,s),v in candidates.get(d,{}).items() if market==m]
            g["v90_any"]=len(rows)
            g["v90_complete9"]=sum(all(x is not None for x in v) for v in rows)
            for k in ("base15","joined_any","complete24","finite_raw_label_5","finite_raw_label_20"):
                g[k]+=0
            require(0<=g["complete24"]<=min(g["v90_complete9"],g["joined_any"])
                    and g["joined_any"]<=min(g["base15"],g["v90_any"])
                    and all(g["finite_raw_label_"+str(h)]<=g["complete24"] for h in (5,20)),"JOIN_CONSERVATION")
            g["base15_without_v90_candidate"]=g["base15"]-g["joined_any"]
            g["v90_without_base15"]=g["v90_any"]-g["joined_any"]
            if d in candidates:
                g["base15_on_v90_signal_dates"]=g["base15"]
            daily.append({"date":d,"market":m,**dict(g)})
    years=defaultdict(Counter)
    total=Counter()
    dates=set()
    for r in daily:
        c={k:v for k,v in r.items() if k not in ("date","market")}
        years[r["date"][:4]].update(c)
        total.update(c)
        if r["complete24"]:
            dates.add(r["date"])
    return {"totals":dict(total),"years":{y:dict(v) for y,v in sorted(years.items())},
            "complete24_signal_dates":len(dates),"daily":daily}

def run(root,supplement,key_hex):
    calendar=list(v90.V88.load_frozen_calendar(root,supplement))
    require(len(calendar)==1216 and calendar==sorted(set(calendar)),"CALENDAR")
    secret=secret_from_key(key_hex)
    roster=v90.V88.roster_from_archive(root,secret)
    require(len(roster)==1429 and sum(m=="twse" for m in roster.values())==901
            and not {"1589","1808"}&set(roster),"ROSTER")
    candidates,digest=load_candidates(root,calendar,secret,roster)
    del secret
    p=Overlap(calendar,candidates)
    proof=join_run(root,calendar,key_hex,on_lag1=p.receive)
    overlap,meta=p.finish(proof)
    require(overlap["totals"]["base15"]==TOTAL and overlap["totals"]["v90_any"]==63417
            and overlap["totals"]["v90_complete9"]==45552
            and overlap["totals"]["joined_any"]==len(p.matched),"FINAL_CONSERVATION")
    return {"status":"V91_EXACT_24_FACTOR_OVERLAP_COMPLETE",**meta,
            "v90_report_sha256":digest,"v90_authenticated_daily_archives":52,
            "fields":list(FIELDS),"complete24_keyed_raw_feature_sha256":p.sha.hexdigest(),
            **overlap,"exact_market_stock_signal_date_only":True,
            "no_carry_forward_or_imputation":True,"historical_publication_time_verified":False,
            "target_dates_roster_verified":False,"survivorship_bias_present":True,
            "raw_labels_not_total_return":True,"actual_cutoff_eligible_24_factor_rows":0,
            "approved_training_rows":0,"approved_total_return_rows":0,"model_fit_runs":0,
            "actual_predictions_issued":0,"model_release":"BLOCKED","trade_authorized":False,
            "http_requests":0,"production_neon_writes":0,"line_messages_sent":0}

def main():
    p=argparse.ArgumentParser(description=__doc__)
    for n in ("root","calendar-supplement","vault","output"):
        p.add_argument("--"+n,type=Path,required=True)
    a=p.parse_args()
    root,out=a.root.absolute(),a.output.absolute()
    require(out.parent==root and out.suffix==".json" and not out.exists() and not out.is_symlink()
            and not any(_is_reparse(x) or not x.is_dir() or (x/".git").exists() for x in (root,*root.parents)),"PRIVATE_OUTPUT")
    from scripts.twse_archive_key_vault import load_archive_key_hex
    key=load_archive_key_hex(a.vault)
    try:
        result=run(root,a.calendar_supplement.absolute(),key)
    finally:
        del key
    v90.V88.v84.write_json(out,result)
    print(json.dumps({k:v for k,v in result.items() if k!="daily"},ensure_ascii=False,indent=2,allow_nan=False))
    print(out)

if __name__=="__main__":
    main()
