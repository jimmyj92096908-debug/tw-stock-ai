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

class LastPanel(Panel):
    def __init__(self,calendar):
        super().__init__(calendar)
        self.last=[]
    def receive(self,m,s,d,source,x,y):
        super().receive(m,s,d,source,x,y)
        if d==LAST_REFERENCE:
            self.last.append((m,s,x.tolist()))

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
        proof=join_run(a.root,calendar,key,on_lag1=panel.receive)
    finally:
        del key
    days,meta=panel.finish(proof)
    rows=panel.last
    matrix=days[len(calendar)-1][:,:15]
    if len(rows)!=len(matrix) or [(m,s) for m,s,x in rows]!=sorted((m,s) for m,s,x in rows):
        raise ValueError("LAST_COHORT_ORDER")
    scores=score_rows(manifest["models"],rows)
    for name in NAMES:
        direct=score_ranked(manifest["models"][name],matrix)
        by_key={(r["market"],r["stock_id"]):r["research_score"] for r in scores[name]}
        replay=np.array([by_key[m,s] for m,s,x in rows])
        if not np.array_equal(direct,replay):
            raise ValueError("SCORING_PARITY")
    counts=Counter(m for m,s,x in rows)
    result={"status":"HISTORICAL_DAILY_FEATURE_CONTRACT_PARITY_PASS",**meta,
            "signal_date":LAST_REFERENCE,"chip_reference_date":calendar[-2],
            "feature_order":FEATURE_ORDER,"historical_cohort_rows":len(rows),
            "historical_cohort_by_market":dict(counts),
            "historical_cohort_sha256":digest(rows),"historical_ranked_matrix_sha256":digest(matrix.tolist()),
            "manifest_sha256":manifest["manifest_sha256"],"dual_score_parity_rows":2*len(rows),
            "legacy_comparison":compare_technical(rows,old),
            "historical_fixture_only":True,"live_feature_parity_verified":False,
            "new_predictions_issued":0,"prospective_holdout_started":False,
            "model_fit_runs":0,"production_neon_writes":0,"line_messages_sent":0,"http_requests":0,
            "model_release":"BLOCKED"}
    write_json(a.output,result)
    print(json.dumps(result,indent=2,allow_nan=False))

if __name__=="__main__":
    main()
