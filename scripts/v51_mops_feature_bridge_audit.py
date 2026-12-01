"""Historical last-session feature parity diagnostic for the pinned 20d candidates."""
import argparse
from collections import Counter
import hashlib
import json
import math
from pathlib import Path
import numpy as np
from scripts.v51_mops_daily_score import validate_manifest,score_rows
from scripts.v51_mops_multiyear import read_bounded
from scripts.v51_mops_candidate_freeze import LAST_REFERENCE,NAMES,score_ranked
from scripts.v51_mops_strict_overlay import MAX_BINDING
from scripts.v51_expanded_chip_fixed_research import Panel,FEATURE_SHA
from scripts.v51_expanded_chip_join import run as join_run
from scripts.v51_issuer_depth import load_frozen_calendar
from scripts.v51_raw_factor_snapshot import FIELDS
from scripts.v51_research_snapshot import enc
from scripts.v51_issuer_3416_cash_capture import write_json
# Legacy raw-price bridge schema only. Do not import the old executable
# price pipeline: its src/build_adjusted_prices.py uses top-level imports.
# The regression test parses its literal declaration without executing it.
FEATURE_NAMES=(
    "raw_ret5","raw_ret20","raw_ma20_gap","raw_ma55_gap",
    "raw_rsi14_fraction","raw_atr14_fraction","raw_volume_vs_ma20",
    "raw_smc_trend","raw_smc_bos_bullish","raw_smc_bos_bearish",
    "raw_smc_choch_bullish","raw_smc_choch_bearish",
)

LEGACY_PIN="d3deb7e94fb96ac721a9c2bb2f5ead35d33597e322765d785bf51df9902642b0"
FEATURE_ORDER=list(FIELDS)+["foreign_net20_over_stored_volume20","trust_net20_over_stored_volume20","dealer_net20_over_stored_volume20"]

def digest(obj):
    return hashlib.sha256(enc(obj)).hexdigest()

def compare_technical(rows,legacy):
    if tuple(FEATURE_NAMES[:6])!=tuple(FIELDS[:6]) or tuple(FEATURE_NAMES[7:])!=tuple(FIELDS[7:]):
        raise ValueError("FEATURE_NAME_DRIFT")
    old={(r["market"],r["stock_id"]):r["technical_smc_features"] for r in legacy}
    new={(m,s):x for m,s,x in rows}
    if len(old)!=len(legacy) or len(new)!=len(rows):
        raise ValueError("DUPLICATE_STOCK")
    common=sorted(old.keys()&new.keys())
    mismatch=Counter()
    exact=0
    for k in common:
        a=old[k]
        if set(a)!=set(FEATURE_NAMES):
            raise ValueError("LEGACY_FEATURE_SCHEMA")
        v=[float(a[name]) for name in FEATURE_NAMES]
        if not all(math.isfinite(z) for z in v):
            raise ValueError("LEGACY_NONFINITE")
        same=[math.isclose(x,y,rel_tol=0,abs_tol=1e-12) for x,y in zip(v,new[k][:12])]
        exact+=all(same)
        mismatch.update(FEATURE_ORDER[i] for i,match in enumerate(same) if not match)
    if not common:
        raise ValueError("NO_COMMON_COHORT")
    return {"same_date_common_stocks":len(common),"all_12_within_tolerance":exact,
            "any_technical_difference":len(common)-exact,"mismatches_by_factor":dict(mismatch),
            "legacy_only_stocks":len(old.keys()-new.keys()),"new_contract_only_stocks":len(new.keys()-old.keys()),
            "comparison_absolute_tolerance":1e-12,
            "legacy_raw_technical_not_interchangeable_by_design":True}

class LatestEligible:
    """Keep keyed unranked rows for the latest >=10 cohort and later dates."""
    def __init__(self):
        self.latest=-1
        self.rows={}
    def add(self,i,row):
        if i<self.latest:
            return
        bucket=self.rows.setdefault(i,[])
        bucket.append(row)
        if len(bucket)==10 and i>self.latest:
            self.latest=i
            self.rows={k:v for k,v in self.rows.items() if k>=i}
    def selected(self,days):
        if not days or self.latest!=max(days):
            raise ValueError("LATEST_ELIGIBLE_DRIFT")
        return self.latest,self.rows[self.latest]

def cutoff_diagnostics(join,available,technical):
    calendar=join.c.calendar
    if len(calendar)<21:
        raise ValueError("SHORT_REFERENCE_CALENDAR")
    i=len(calendar)-1
    required=calendar[i-20:i]
    out={}
    for market in ("twse","tpex"):
        keys=[(m,s) for m,s,x in technical if m==market]
        normalized={k for k,v in join.chips.items() if k[0]==market and np.isfinite(v[i-1]).all()}
        price_keys={k for k,v in join.c.bars.items() if k[0]==market and np.all(v[i-20:i]>0)}
        paired=set(keys)
        out[market]={"required_prior_20_sessions":required,
                     "missing_daily_institutional_dates":[d for d in required if d not in available[market]],
                     "technical_vectors_at_cutoff":len(keys),
                     "positive_price_volume_window_stocks":len(price_keys),
                     "normalized_prior_chip_window_stocks":len(normalized),
                     "technical_and_chip_intersection":len(paired&normalized),
                     "technical_without_prior_chip":len(paired-normalized)}
    return out

class LastPanel(Panel):
    def __init__(self,calendar):
        super().__init__(calendar)
        self.latest=LatestEligible()
        self.cutoff_raw=[]
        self.cutoff_adjusted=[]
        self.diagnostics=None
    def receive(self,m,s,d,source,x,y):
        super().receive(m,s,d,source,x,y)
        self.latest.add(self.index[d],(m,s,x.tolist()))
    def pair_audit(self,raw,adj):
        if raw[2]==LAST_REFERENCE:
            self.cutoff_raw.append((raw[0],raw[1],raw[3]))
            self.cutoff_adjusted.append((adj[0],adj[1],adj[3]))
    def complete_audit(self,join,available):
        self.diagnostics=cutoff_diagnostics(join,available,self.cutoff_adjusted)

def score_parity(models,rows,matrix):
    keys=[(m,s) for m,s,x in rows]
    if len(rows)!=len(matrix) or keys!=sorted(set(keys)):
        raise ValueError("LATEST_COHORT_ORDER")
    scores=score_rows(models,rows)
    for name in NAMES:
        direct=score_ranked(models[name],matrix)
        by_key={(r["market"],r["stock_id"]):r["research_score"] for r in scores[name]}
        replay=np.array([by_key[m,s] for m,s,x in rows])
        if not np.array_equal(direct,replay):
            raise ValueError("SCORING_PARITY")
    return 2*len(rows)

def main():
    p=argparse.ArgumentParser(description=__doc__)
    for name in ("root","calendar-supplement","vault","manifest","output"):
        p.add_argument("--"+name,required=True,type=Path)
    a=p.parse_args()
    if a.output.exists():
        raise ValueError("output exists")
    manifest=validate_manifest(json.loads(read_bounded(a.manifest,MAX_BINDING)))
    inc=a.root/"v51-institutional-incremental"
    old=json.loads(read_bounded(inc/"v51-incremental-factor-dry-run-20261128-185151-778477.json",MAX_BINDING))["private_feature_rows"]
    if len(old)!=1503 or digest(old)!=LEGACY_PIN or any(r["signal_date"]!=LAST_REFERENCE for r in old):
        raise ValueError("LEGACY_PIN_DRIFT")
    calendar=load_frozen_calendar(a.root,a.calendar_supplement)
    if calendar[-1]!=LAST_REFERENCE:
        raise ValueError("CALENDAR_DRIFT")
    panel=LastPanel(calendar)
    from scripts.twse_archive_key_vault import load_archive_key_hex
    key=load_archive_key_hex(a.vault)
    try:
        proof=join_run(a.root,calendar,key,on_lag1=panel.receive,
                       on_pair_audit=panel.pair_audit,on_complete_audit=panel.complete_audit)
    finally:
        del key
    days,meta=panel.finish(proof)
    i,rows=panel.latest.selected(days)
    matrix=days[i][:,:15]
    if panel.diagnostics is None:
        raise ValueError("CUTOFF_DIAGNOSTICS_MISSING")
    cutoff_count=sum(v["technical_and_chip_intersection"] for v in panel.diagnostics.values())
    cutoff_index=len(calendar)-1
    if (cutoff_index in days)!=(cutoff_count>=10):
        raise ValueError("CUTOFF_COHORT_CONSERVATION")
    if cutoff_count>=10 and len(days[cutoff_index])!=cutoff_count:
        raise ValueError("CUTOFF_COUNT_DRIFT")
    counts=Counter(m for m,s,x in rows)
    same_date_raw=compare_technical(panel.cutoff_raw,old) if set((m,s) for m,s,x in panel.cutoff_raw)&set((r["market"],r["stock_id"]) for r in old) else None
    same_date_adjusted=compare_technical(panel.cutoff_adjusted,old) if same_date_raw is not None else None
    result={"status":"HISTORICAL_FEATURE_PARITY_AND_CUTOFF_GAP_DIAGNOSTIC_COMPLETE",**meta,
            "price_reference_cutoff":LAST_REFERENCE,"cutoff_eligible_model_cohort_rows":cutoff_count,
            "cutoff_model_cohort_eligible":cutoff_count>=10,
            "latest_eligible_signal_date":calendar[i],"chip_reference_date":calendar[i-1],
            "reference_sessions_after_latest_eligible_signal":cutoff_index-i,
            "cutoff_diagnostics":panel.diagnostics,
            "feature_order":FEATURE_ORDER,"historical_cohort_rows":len(rows),
            "historical_cohort_by_market":dict(counts),
            "historical_cohort_sha256":digest(rows),"historical_ranked_matrix_sha256":digest(matrix.tolist()),
            "manifest_sha256":manifest["manifest_sha256"],"dual_score_parity_rows":score_parity(manifest["models"],rows,matrix),
            "legacy_comparison_date":LAST_REFERENCE,
            "legacy_vs_pinned_raw_technical":same_date_raw,
            "legacy_vs_reference_adjusted_technical":same_date_adjusted,
            "no_stale_signal_substitution":True,"historical_fixture_only":True,
            "live_feature_parity_verified":False,
            "new_predictions_issued":0,"prospective_holdout_started":False,
            "model_fit_runs":0,"production_neon_writes":0,"line_messages_sent":0,"http_requests":0,
            "model_release":"BLOCKED"}
    write_json(a.output,result)
    print(json.dumps(result,indent=2,allow_nan=False))

if __name__=="__main__":
    main()
