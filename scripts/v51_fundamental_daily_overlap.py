"""Exact-date overlap of sparse financial candidates and pinned daily lag1 panel.
No fill-forward, no financial label admission, no new model fit.
"""
import argparse
from collections import Counter,defaultdict
import json
from pathlib import Path
import numpy as np
from scripts.v51_integrated_ridge_research import load_panel,FUND,PANEL_HASH,N
from scripts.v51_fundamental_density_audit import FLAGS
from scripts.v51_expanded_chip_fixed_research import Panel,FEATURE_SHA,TOTAL
from scripts.v51_expanded_chip_join import run as join_run
from scripts.v51_issuer_depth import load_frozen_calendar
from scripts.v51_issuer_3416_cash_capture import write_json
from scripts.v51_continuation_seed import _is_reparse

class Coverage:
    def __init__(self,calendar):
        self.calendar=set(calendar)
        self.sparse={}
        self.matched=set()
        self.by_year=defaultdict(Counter)
        self.by_market=defaultdict(Counter)
        self.daily_dates=set()
        self.sparse_dates=set()
        self.match_dates=set()
        self.daily_rows=0

    def receive_sparse(self,k,row,x):
        m,s,d=k
        if m not in ("twse","tpex") or s in ("1589","1808") or d not in self.calendar or k in self.sparse:
            raise ValueError("FUSION_SPARSE_KEY")
        if np.asarray(x).shape!=(9,) or np.isinf(x).any():
            raise ValueError("FUSION_SPARSE_VALUES")
        flags=[row["fundamental_provenance"][f] for f in FLAGS]
        if any(type(v) is not bool for v in flags):
            raise ValueError("FUSION_FLAGS")
        mask=tuple(bool(v) for v in np.isfinite(x[3:]))
        self.sparse[k]=(mask,tuple(flags))
        self.sparse_dates.add(d)
        for c in (self.by_year[d[:4]],self.by_market[m]):
            c["sparse_rows"]+=1
            c["sparse_all_six_numeric"]+=int(all(mask))
            c["sparse_all_three_provenance_flags"]+=int(all(flags))

    def receive_daily(self,m,s,d):
        if m not in ("twse","tpex") or s in ("1589","1808") or d not in self.calendar:
            raise ValueError("FUSION_DAILY_KEY")
        self.daily_rows+=1
        self.daily_dates.add(d)
        k=(m,s,d)
        counters=(self.by_year[d[:4]],self.by_market[m])
        for c in counters:
            c["daily_rows"]+=1
        if k not in self.sparse:
            return
        if k in self.matched:
            raise ValueError("FUSION_DUPLICATE_MATCH")
        self.matched.add(k)
        self.match_dates.add(d)
        mask,flags=self.sparse[k]
        for c in counters:
            c["exact_overlap_rows"]+=1
            c["overlap_all_six_numeric"]+=int(all(mask))
            c["overlap_any_numeric"]+=int(any(mask))
            c["overlap_all_three_provenance_flags"]+=int(all(flags))
            c["overlap_all_six_and_flags"]+=int(all(mask) and all(flags))
            for name,v in zip(FUND,mask):
                c["numeric_"+name]+=int(v)
                c["numeric_and_all_flags_"+name]+=int(v and all(flags))

    def report(self):
        def summarize(groups):
            result={}
            for k,c in sorted(groups.items()):
                total=c["daily_rows"]
                n=c["exact_overlap_rows"]
                if n>min(total,c["sparse_rows"]) or c["overlap_all_six_and_flags"]>c["overlap_all_six_numeric"]:
                    raise ValueError("FUSION_CONSERVATION")
                names=("daily_rows","sparse_rows","exact_overlap_rows","overlap_any_numeric","overlap_all_six_numeric",
                       "overlap_all_three_provenance_flags","overlap_all_six_and_flags",
                       "sparse_all_six_numeric","sparse_all_three_provenance_flags")
                result[k]={**{n:c[n] for n in names},
                    "exact_overlap_fraction_of_daily":n/total if total else None,
                    "numeric_by_factor":{f:c["numeric_"+f] for f in FUND},
                    "numeric_and_all_flags_by_factor":{f:c["numeric_and_all_flags_"+f] for f in FUND}}
            return result
        for groups in (self.by_year,self.by_market):
            if (sum(c["daily_rows"] for c in groups.values())!=self.daily_rows
                or sum(c["sparse_rows"] for c in groups.values())!=len(self.sparse)
                or sum(c["exact_overlap_rows"] for c in groups.values())!=len(self.matched)):
                raise ValueError("FUSION_TOTALS")
        return {"daily_rows":self.daily_rows,"daily_dates":len(self.daily_dates),"sparse_rows":len(self.sparse),
                "sparse_dates":len(self.sparse_dates),"exact_overlap_rows":len(self.matched),"exact_overlap_dates":len(self.match_dates),
                "daily_without_exact_financial_row":self.daily_rows-len(self.matched),
                "sparse_without_exact_daily_row":len(self.sparse)-len(self.matched),
                "exact_overlap_fraction_of_daily":len(self.matched)/self.daily_rows if self.daily_rows else None,
                "by_year":summarize(self.by_year),"by_market":summarize(self.by_market)}

def run(root,calendar,key):
    cov=Coverage(calendar)
    sparse=load_panel(root,calendar,on_numeric=cov.receive_sparse)
    if len(sparse.seen)!=N or len(cov.sparse)!=N:
        raise ValueError("FUSION_PINNED_SPARSE")
    del sparse
    panel=Panel(calendar)
    def receive(m,s,d,source,x,y):
        panel.receive(m,s,d,source,x,y)
        cov.receive_daily(m,s,d)
    proof=join_run(root,calendar,key,on_lag1=receive)
    days,meta=panel.finish(proof)
    if (meta["research_rows"]!=TOTAL or cov.daily_rows!=TOTAL or len(cov.daily_dates)!=810
        or meta["small_cohort_excluded_rows"]!=0 or meta["keyed_feature_sha256"]!=FEATURE_SHA):
        raise ValueError("FUSION_PINNED_DAILY")
    return {"status":"EXACT_DATE_FUNDAMENTAL_DAILY_OVERLAP_AUDIT_COMPLETE","sparse_panel_sha256":PANEL_HASH,
            "daily_feature_sha256":FEATURE_SHA,**cov.report(),
            "all_three_flags_not_independent_publication_or_vintage_proof":True,
            "original_candidate_numeric_values_not_promoted":True,"financial_repair_overlays_not_applied":True,
            "forward_fill_rows":0,"historical_point_in_time_verified":False,"approved_training_rows":0,
            "model_fit_runs":0,"new_predictions_issued":0,"http_requests":0,"production_neon_writes":0,
            "line_messages_sent":0,"model_release":"BLOCKED","trade_authorized":False}

def main():
    p=argparse.ArgumentParser(description=__doc__)
    for n in ("root","calendar-supplement","vault","output"):
        p.add_argument("--"+n,type=Path,required=True)
    a=p.parse_args()
    if (a.output.parent.resolve()!=a.root.resolve() or a.output.suffix!=".json"
        or a.output.exists() or a.output.is_symlink() or any(_is_reparse(x) for x in (a.root,*a.root.parents))):
        raise ValueError("FUSION_OUTPUT")
    calendar=load_frozen_calendar(a.root,a.calendar_supplement)
    if calendar[-1]!="2026-11-27":
        raise ValueError("FUSION_REFERENCE")
    from scripts.twse_archive_key_vault import load_archive_key_hex
    key=load_archive_key_hex(a.vault)
    try:
        r=run(a.root,calendar,key)
    finally:
        del key
    write_json(a.output,r)
    print(json.dumps(r,indent=2,allow_nan=False))

if __name__=="__main__":
    main()
