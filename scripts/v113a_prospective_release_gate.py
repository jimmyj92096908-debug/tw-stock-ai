"""V113A: prospective protocol draft and fail-closed research release gate.

Reads pinned historical audit and holding reports. No training, inference,
real prediction timestamps, data acquisition, orders or release. A calendar
schedule can be tested independently, but cannot activate the protocol.
"""
import argparse
from datetime import date,datetime,timedelta,timezone
import hashlib
import json
from pathlib import Path
from scripts import v111_model_reliability_audit as e
from scripts import v112g_daily_intraday_fusion as g

c=e.c
p=e.p
require=e.require
AUDIT_SHA="a2bb31cf4f7ac6394f41044ca41ff3e45b2ca7db4dff6cd87f9340e0e730e748"
HOLDING_SHA=g.REPORT_SHA
CUTOFF=date(2026,11,27)
TZ=timezone(timedelta(hours=8))
HORIZONS=(5,20)
COSTS=(10,25,50)
BLOCKERS=(
    "FROZEN_FITTED_ARTIFACT_AND_FULL_EXECUTABLE_DEPENDENCY_HASHES_MISSING",
    "POINT_IN_TIME_FEATURE_AVAILABILITY_UNVERIFIED",
    "ELIGIBLE_HISTORICAL_AND_CURRENT_ROSTER_UNVERIFIED",
    "CORPORATE_ACTION_AND_TOTAL_RETURN_LABELS_UNAPPROVED",
    "EXECUTION_AND_TRANSACTION_COST_EVIDENCE_UNVERIFIED",
    "OFFICIAL_FUTURE_SESSION_SCHEDULE_NOT_REGISTERED",
    "INDEPENDENT_PREOUTCOME_TIMESTAMP_AND_ARCHIVE_NOT_ESTABLISHED",
    "PROSPECTIVE_OUTCOMES_NOT_OBSERVED",
    "PORTFOLIO_CASH_LEDGER_AND_RISK_VALIDATION_MISSING",
)

def digest(obj):
    return hashlib.sha256(json.dumps(obj,ensure_ascii=False,sort_keys=True,
        separators=(",",":"),allow_nan=False).encode("utf-8")).hexdigest()

def verify_reports(a,h):
    require(a["status"]=="V111E_MODEL_RELIABILITY_AUDIT_COMPLETE"
        and a["baseline_sha256"]==e.d.PARENT_SHA
        and a["matched_matrix_sha256"]==e.d.MATRIX_SHA
        and a["research_rows"]==c.TOTAL and a["market_windows"]==188
        and a["fold_date_slots"]==94 and a["retrospective_only"] is True
        and a["candidate_policy"]=="KEEP_BASE15_AS_RESEARCH_REFERENCE_NO_WINNER_SELECTED"
        and a["prospective_protocol_draft"]["status"]=="NOT_ACTIVATED","AUDIT_SCOPE")
    require(h["status"]=="V111H_DYNAMIC_HOLDING_RESEARCH_COMPLETE"
        and h["baseline_sha256"]==e.d.PARENT_SHA
        and h["matched_matrix_sha256"]==e.d.MATRIX_SHA
        and h["research_rows"]==c.TOTAL and h["observation_cutoff"]==CUTOFF.isoformat()
        and h["replayed_screened_rows"]==522085 and h["signals"]==96
        and h["assumed_entries"]==65 and h["rejected_entries"]==31
        and h["no_fixed_exit_deadline"] is True and h["open_positions_not_realized"] is True
        and h["corporate_actions_verified"] is False and h["fillability_assumed_not_verified"] is True,
        "HOLDING_SCOPE")
    for r in (a,h):
        require(r["model_release"]=="BLOCKED" and r["trade_authorized"] is False
            and r["model_selected"] is False and r["true_prospective_holdout"] is False
            and r["historical_availability_verified"] is False
            and r["historical_roster_verified"] is False and r["survivorship_bias_present"] is True
            and r["raw_price_labels_only"] is True
            and all(type(r[k]) is int and r[k]==0 for k in (
                "approved_training_rows","approved_total_return_rows","actual_predictions_issued",
                "model_artifacts_persisted","production_neon_writes","line_messages_sent")),"RELEASE_SCOPE")
    require(len(g.extract_scores(h))==96,"HOLDING_SCORE_SCOPE")

def schedule(sessions,registered_at,horizon):
    """Candidate schedule only; supplied dates are NOT official calendar proof.

    Signal is after the close on session i, entry next session open, endpoint
    close on i+h. Separate horizons; no overlap within each horizon.
    """
    days=tuple(sessions)
    require(type(horizon) is int and horizon in HORIZONS,"HORIZON")
    require(isinstance(registered_at,datetime) and registered_at.tzinfo is not None
        and registered_at.utcoffset() is not None,"REGISTRATION_TIME")
    day=registered_at.astimezone(TZ).date()
    require(day>=CUTOFF and len(days)<=2000 and len(days)>horizon
        and all(type(x) is date and x.weekday()<5 and x>day for x in days)
        and list(days)==sorted(set(days)),"FUTURE_CALENDAR_SCOPE")
    rows=[]
    for j in range(0,len(days)-horizon,horizon+1):
        rows.append({"signal_date":days[j].isoformat(),"entry_date":days[j+1].isoformat(),
            "endpoint_date":days[j+horizon].isoformat(),"horizon":horizon})
    return {"registered_at_declared":registered_at.astimezone(TZ).isoformat(),
        "horizon":horizon,"candidate_schedule":rows,"official_calendar_verified":False,
        "activated":False,"calendar_sha256":digest([x.isoformat() for x in days])}

def protocol():
    return {"status":"DRAFT_NOT_ACTIVATED","reference_model":"base15",
        "challengers":["market21","regime36"],"model_winner_selected":False,
        "historical_cutoff":CUTOFF.isoformat(),"reference_features":list(c.NAMES),
        "reference_feature_count":15,"ranking":"within_market_and_signal_date",
        "selection":"top_ceiling_20_percent_preoutcome_no_replacement",
        "tie_break":"stock_id_ascending","horizons":list(HORIZONS),
        "slippage_bps_sensitivity":list(COSTS),"primary_comparison_slippage_bps":25,
        "schedule_stride":"horizon_plus_one_reference_sessions",
        "entry":"next_reference_session_open_scenario_not_verified_fill",
        "fixed_horizon_endpoint":"signal_index_plus_horizon_close",
        "dynamic_holding":"separate_research_arm_no_forced_20_session_exit",
        "dynamic_open_marks_not_realized":True,"no_retroactive_predictions":True,
        "no_parameter_changes_during_evaluation":True,
        "missing_selected_outcome":"window_net_unknown_no_imputation",
        "outcomes_and_scores_separately_archived":True,
        "excluded_symbols":["1589","1808"],"exclude_delisted_from_live_eligible_roster":True,
        "raw_price_results_not_total_return":True,"historical_signals_not_prospective":True,
        "required_preoutcome_envelope":["frozen_artifact_sha256","executable_dependency_manifest_sha256",
            "feature_schema_sha256","eligible_roster_sha256","asof_feature_batch_sha256",
            "registered_calendar_sha256","registered_protocol_sha256","signal_date",
            "source_availability_evidence_sha256","prediction_rows_sha256",
            "independent_timestamp_receipt"],"activation_blockers":list(BLOCKERS)}

def build(a,h):
    verify_reports(a,h)
    draft=protocol()
    return {"status":"V113A_PROSPECTIVE_PROTOCOL_DRAFT_READY",
        "audit_sha256":AUDIT_SHA,"holding_sha256":HOLDING_SHA,
        "historical_research_rows":c.TOTAL,"historical_signal_paths":96,
        "protocol":draft,"protocol_sha256":digest(draft),
        "prospective_protocol_activated":False,"official_future_calendar_registered":False,
        "frozen_fitted_artifacts":0,"prospective_predictions":0,"prospective_settlements":0,
        "approved_training_rows":0,"approved_total_return_rows":0,"model_fit_runs":0,
        "http_requests":0,"production_neon_writes":0,"line_messages_sent":0,"orders_submitted":0,
        "trade_authorized":False,"model_release":"BLOCKED"}

def run(root,audit,holding):
    root,audit,holding=map(lambda q:Path(q).absolute(),(root,audit,holding))
    require(root.is_dir() and audit.parent==holding.parent==root
        and not any(p._is_reparse(q) or not q.is_dir() or (q/".git").exists()
            for q in (root,*root.parents)),"PRIVATE_SCOPE")
    a=c.b.a.pinned(audit,AUDIT_SHA,16*1024*1024)
    h=c.b.a.pinned(holding,HOLDING_SHA,16*1024*1024)
    return build(a,h)

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    for name in ("root","audit","holding"):parser.add_argument("--"+name,type=Path,required=True)
    x=parser.parse_args()
    print(json.dumps(run(x.root,x.audit,x.holding),ensure_ascii=False,indent=2,allow_nan=False))

if __name__=="__main__":main()
