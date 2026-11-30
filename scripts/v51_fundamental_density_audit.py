"""Read-only audit of signal-date density and financial repair input schemas."""
import argparse
from collections import Counter,defaultdict
import hashlib
import json
import math
from pathlib import Path
import re
import numpy as np
from scripts.v51_integrated_ridge_research import load_panel,FUND,PANEL_HASH,unique,finite,reject
from scripts.v51_issuer_depth import load_frozen_calendar,EXPECTED_HASH

REPAIR_PATHS=(
    "v91-priority-roe-reconstruction/v91-roe-20261130-013134-958307.json",
    "v94-original-cache-review/v94-cache-review-20261130-015239-516508.json",
)
FLAGS=("historical_publication_verified","historical_vintage_verified","signal_time_verified")
LIMIT=128*1024**2
FIELD=re.compile(r"[a-zA-Z_][a-zA-Z_0-9]{0,127}")

class Density:
    def __init__(self,calendar):
        self.calendar=calendar
        self.index={d:i for i,d in enumerate(calendar)}
        self.dates=defaultdict(Counter)
        self.provenance_fields=Counter()
        self.quality=Counter()
    def consume(self,k,row,x):
        m,s,d=k
        if d not in self.index or s in ("1589","1808"):
            raise ValueError("OUT_OF_SCOPE_PANEL")
        c=self.dates[d]
        c["panel_rows"]+=1
        prov=row["fundamental_provenance"]
        self.provenance_fields.update(prov.keys())
        flags=[]
        for f in FLAGS:
            if type(prov[f]) is not bool:
                raise ValueError("PROVENANCE_FLAG")
            flags.append(prov[f])
            c[f+"_true"]+=int(prov[f])
        c["all_three_flags_true"]+=int(all(flags))
        c["numeric_all_six"]+=int(np.isfinite(x[3:]).all())
        c["numeric_all_nine"]+=int(np.isfinite(x).all())
        c["chip_numeric"]+=int(np.isfinite(x[:3]).all())
        c["numeric_all_six_and_flags_true"]+=int(all(flags) and np.isfinite(x[3:]).all())
        q=row["fundamental_quality_status"]
        if not isinstance(q,dict) or set(q)!=set(FUND):
            raise ValueError("QUALITY_SCHEMA")
        if not np.isfinite(x[6]):
            reason=q["pe_ratio_research_candidate"]
            if reason not in ("EPS_MISSING","NONPOSITIVE_EPS","SIGNAL_CLOSE_MISSING_OR_CONFLICT"):
                raise ValueError("UNEXPECTED_PE_REASON")
            self.quality[reason]+=1
            c["pe_"+reason.lower()]+=1
            if reason=="NONPOSITIVE_EPS":
                if not np.isfinite(x[4]) or x[4]>0:
                    raise ValueError("NONPOSITIVE_EPS_INCONSISTENT")
                c["earnings_yield_candidate_requires_price_proof"]+=1
    def report(self):
        years={}
        for year in sorted({d[:4] for d in self.calendar}):
            sessions=[d for d in self.calendar if d.startswith(year)]
            days=sorted(d for d in self.dates if d.startswith(year))
            totals=Counter()
            for d in days:
                totals.update(self.dates[d])
            gaps=[self.index[b]-self.index[a] for a,b in zip(days,days[1:])]
            years[year]={"reference_sessions":len(sessions),"panel_signal_dates":len(days),
                         "reference_sessions_without_panel":len(sessions)-len(days),
                         "max_signal_gap_sessions":max(gaps,default=None),
                         "median_signal_gap_sessions":float(np.median(gaps)) if gaps else None,
                         "counts":dict(totals)}
        return {"by_year":years,"panel_signal_dates":len(self.dates),
                "signal_date_counts":[{"signal_date":d,**c} for d,c in sorted(self.dates.items())],
                "provenance_field_names":dict(self.provenance_fields),
                "pe_missing_reasons":dict(self.quality)}

def field_names(obj):
    # Report schema, not row values or arbitrary dynamic identity keys.
    return sorted(k for k in obj if isinstance(k,str) and FIELD.fullmatch(k))

def shape(obj):
    if not isinstance(obj,dict):
        raise ValueError("REPAIR_ROOT")
    arrays={}
    groups={}
    for k in field_names(obj):
        v=obj[k]
        if isinstance(v,list):
            fields=defaultdict(Counter)
            kinds=Counter()
            for row in v:
                kinds[type(row).__name__]+=1
                if isinstance(row,dict):
                    for f in field_names(row):
                        fields[f][type(row[f]).__name__]+=1
                        if isinstance(row[f],dict):
                            for sub in field_names(row[f]):
                                fields[f+"."+sub][type(row[f][sub]).__name__]+=1
                    if len(fields)>512:
                        raise ValueError("REPAIR_SCHEMA_LIMIT")
            arrays[k]={"rows":len(v),"row_types":dict(kinds),"fields":dict(fields)}
        elif isinstance(v,dict):
            groups[k]={"field_names":field_names(v),"field_count":len(v)}
    return {"root_fields":field_names(obj),"arrays":arrays,"object_groups":groups}

def inspect_repair(root,relative):
    p=root/relative
    if not p.is_file():
        return {"file":relative,"status":"NOT_FOUND"}
    if p.resolve().is_relative_to(root.resolve()) is False:
        raise ValueError("REPAIR_PATH_ESCAPE")
    before=p.stat()
    if not 0<before.st_size<=LIMIT:
        return {"file":relative,"status":"SIZE_LIMIT_NOT_INSPECTED","bytes":before.st_size}
    raw=p.read_bytes()
    after=p.stat()
    if (len(raw)!=before.st_size or (before.st_size,before.st_mtime_ns)!=(after.st_size,after.st_mtime_ns)):
        raise ValueError("REPAIR_FILE_CHANGED")
    digest=hashlib.sha256(raw).hexdigest()
    try:
        obj=json.loads(raw.decode("utf-8-sig"),object_pairs_hook=unique,parse_float=finite,parse_constant=reject)
        schema=shape(obj)
    except (ValueError,UnicodeError,RecursionError):
        return {"file":relative,"status":"SCHEMA_NOT_ACCEPTED","bytes":len(raw),"sha256":digest}
    return {"file":relative,"status":"SCHEMA_INSPECTED_NOT_APPROVED","bytes":len(raw),"sha256":digest,**schema}

def run(root,calendar):
    a=Density(calendar)
    panel=load_panel(root,calendar,on_numeric=a.consume)
    if len(panel.seen)!=63291 or sum(c["panel_rows"] for c in a.dates.values())!=63291:
        raise ValueError("PANEL_CONSERVATION")
    if dict(a.quality)!={"EPS_MISSING":1257,"NONPOSITIVE_EPS":12191,"SIGNAL_CLOSE_MISSING_OR_CONFLICT":129}:
        raise ValueError("PE_BASELINE_DRIFT")
    # Only inventory file names; never select an unverified revision automatically.
    candidates=[]
    for folder in (root,root/"v51-institutional-incremental"):
        if folder.is_dir():
            for p in folder.iterdir():
                name=p.name.lower()
                if p.is_dir() and ("cashflow" in name or "cash-flow" in name or "cash_flow" in name):
                    candidates.append(str(p.relative_to(root)))
                elif p.is_file() and p.suffix.lower()==".json" and ("cashflow" in name or "cash-flow" in name or "cash_flow" in name):
                    candidates.append(str(p.relative_to(root)))
    if len(candidates)>128:
        raise ValueError("CASHFLOW_INVENTORY_LIMIT")
    return {"status":"FUNDAMENTAL_DENSITY_AND_REPAIR_SCHEMA_AUDIT_COMPLETE",
            "panel_sha256":PANEL_HASH,"reference_sha256":EXPECTED_HASH,
            "panel_rows":len(panel.seen),**a.report(),
            "repair_files":[inspect_repair(root,p) for p in REPAIR_PATHS],
            "cashflow_candidate_paths":sorted(candidates),
            "nonpositive_eps_is_pe_not_applicable":True,
            "earnings_yield_not_calculated_or_approved":True,
            "provenance_flags_not_independent_publication_evidence":True,
            "reference_sessions_not_independent_tpex_calendar":True,
            "repair_values_not_joined":True,"model_fit_runs":0,
            "approved_training_rows":0,"approved_total_return_rows":0,
            "historical_point_in_time_verified":False,"production_neon_writes":0,
            "line_messages_sent":0,"http_requests":0,"model_release":"BLOCKED"}

if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--root",type=Path,required=True)
    p.add_argument("--calendar-supplement",type=Path,required=True)
    a=p.parse_args()
    print(json.dumps(run(a.root,load_frozen_calendar(a.root,a.calendar_supplement)),indent=2,allow_nan=False))
