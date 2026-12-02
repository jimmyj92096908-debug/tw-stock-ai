"""Audit a proposed fixed-session execution policy without producing returns or scores."""
import argparse
from collections import Counter, defaultdict
from hashlib import sha256
import json
from math import isfinite
from pathlib import Path

from scripts.v51_expanded_chip_fixed_research import FEATURE_SHA, TOTAL
from scripts.v51_expanded_chip_join import run as join_research_cohort
from scripts.v51_institutional_daily_windows import update_hash
from scripts.v51_issuer_depth import load_frozen_calendar
from scripts.v51_probability_calibration import schedule
from scripts.v60_validation_label_audit import EXPECTED
from scripts.v60_validation_offline_replay import pinned, require, run as replay_validation


ALLOCATION_NAME = "v60-allocation-research-20261202.json"
ALLOCATION_SHA = "37cec5331ca06e5d0942df80d87756c2a90fcbda031dee7d93878188bcfcc10e"
CALIBRATION_NAME = "v51-probability-calibration-20261201.json"
CALIBRATION_SHA = "350fa5a92d813fbdd0a377d64b2f68e0ae59834fe7dceef19c671ab573e4ff3a"
PERIODS = (("validation", "calibration", "2025"), ("diagnostic", "test", "2026"))
EXPECTED_BLOCKS = {
    5: {"ENTRY_AND_EXIT_GAP": 2, "ENTRY_GAP": 2, "EXIT_GAP": 19, "INTERNAL_PATH_GAP": 20},
    20: {"ENTRY_GAP": 3, "EXIT_GAP": 12, "INTERNAL_PATH_GAP": 37},
}


def projected_state(entry, exit_day, gaps, through):
    """Use only gap observations at or before the supplied session cutoff."""
    if through < entry:
        return "ENTRY_PENDING"
    if entry in gaps:
        return "SKIP_ENTRY_UNUSABLE_BAR"
    if through < exit_day:
        return "EXIT_PENDING"
    if exit_day in gaps:
        return "UNSETTLED_EXIT_UNUSABLE_BAR"
    if any(entry < day < exit_day for day in gaps):
        return "HOLDING_PATH_INCOMPLETE"
    return "PATH_AVAILABLE_FILL_UNVERIFIED"


def index_affected(replay, calendar):
    index = {day: i for i, day in enumerate(calendar)}
    affected = defaultdict(list)
    seen = set()
    for row in replay["affected_validation_windows"]:
        h, market, stock, signal = (row[k] for k in ("horizon", "market", "stock_id", "signal_date"))
        key = h, market, stock, signal
        i = index[signal]
        entry, exit_day = row["entry_date"], row["exit_date"]
        defects = set(row["path_gap_dates"])
        require(key not in seen and h in EXPECTED and i+h < len(calendar) and market in {"twse", "tpex"}
                and stock not in {"1589", "1808"} and entry == calendar[i+1] and exit_day == calendar[i+h]
                and len(defects) == len(row["path_gap_dates"]) > 0
                and defects <= set(calendar[i+1:i+h+1])
                and row["entry_blocked"] is (entry in defects)
                and row["exit_blocked"] is (exit_day in defects)
                and row["return_label"] is None and row["score_time_halt_feature"] is None,
                "POLICY_AFFECTED_KEY")
        seen.add(key)
        gap = {(True, True): "ENTRY_AND_EXIT_GAP", (True, False): "ENTRY_GAP",
               (False, True): "EXIT_GAP", (False, False): "INTERNAL_PATH_GAP"}[
                   entry in defects, exit_day in defects]
        affected[h, signal].append({
            "market": market, "stock_id": stock, "gap_kind": gap,
            "planned_entry_date": entry, "planned_exit_date": exit_day,
            "execution_policy_state": projected_state(entry, exit_day, defects, exit_day),
            "original_gap_dates": sorted(defects), "settled_proceeds": None, "return_label": None,
            "fill_verified": False,
        })
    return affected


def audit_period(records, summary, calibration, affected, calendar, h, year, calibration_prefix):
    index = {day: i for i, day in enumerate(calendar)}
    start = next(i for i, day in enumerate(calendar) if day.startswith(year))
    end = max(i for i, day in enumerate(calendar) if day.startswith(year)) + 1
    signals = [index[row["signal_date"]] for row in records]
    require(records and signals == schedule(signals, start, end, h), "POLICY_WINDOW_SEQUENCE")
    windows = []
    for i, row in zip(signals, records, strict=True):
        signal = calendar[i]
        missing = affected.pop((h, signal), [])
        count, selected, absent, selected_absent = (row[k] for k in (
            "cohort_rows", "selected_rows", "missing_labels", "selected_missing_labels",
        ))
        require(all(type(x) is int for x in (count, selected, absent, selected_absent)) and count >= 10
                and selected == (count+4)//5 and absent == len(missing) <= count
                and 0 <= selected_absent <= min(selected, absent)
                and absent-selected_absent <= count-selected
                and row["exit_date"] == calendar[i+h]
                and bool(row["results"]) == (absent == 0), "POLICY_WINDOW_CONSERVATION")
        windows.append({
            "signal_date": signal, "planned_entry_date": calendar[i+1], "planned_exit_date": calendar[i+h],
            "cohort_rows_retained": count, "baseline_observed_outcome_rows": count-absent,
            "baseline_missing_outcome_rows": absent, "frozen_selected_rows": selected,
            "frozen_selected_missing_rows": selected_absent,
            "affected_rows": missing, "benchmark_return": None, "portfolio_return": None,
        })
    total = sum(w["cohort_rows_retained"] for w in windows)
    missing_total = sum(w["baseline_missing_outcome_rows"] for w in windows)
    complete = sum(not w["baseline_missing_outcome_rows"] for w in windows)
    require((summary["scheduled_windows"], summary["complete_windows"], summary["missing_windows"],
             summary["missing_labels"]) == (len(windows), complete, len(windows)-complete, missing_total)
            and summary["selected_validation_policy"] is None
            and summary["full_scheduled_coverage"] is (complete == len(windows)), "POLICY_ALLOCATION_PARITY")
    for model in calibration:
        require(model["last_training_exit"] < "2025-01-01"
                and (model[calibration_prefix + "_windows"], model[calibration_prefix + "_labeled_rows"],
                     model[calibration_prefix + "_missing_labels"], model[calibration_prefix + "_first_signal"],
                     model[calibration_prefix + "_last_exit"])
                == (len(windows), total-missing_total, missing_total, windows[0]["signal_date"],
                    windows[-1]["planned_exit_date"]), "POLICY_CALIBRATION_PARITY")
    return {
        "cohort_rows_retained": total, "baseline_observed_outcome_rows": total-missing_total,
        "baseline_missing_outcome_rows": missing_total, "scheduled_windows": len(windows),
        "complete_baseline_windows": complete,
        "frozen_selected_missing_rows": sum(w["frozen_selected_missing_rows"] for w in windows),
        "windows": windows,
    }


def audit(allocation, calibration, replay, calendar):
    for report, status in (
        (allocation, "V60_ALLOCATION_POLICY_RESEARCH_COMPLETE"),
        (calibration, "CHRONOLOGICAL_DIRECTION_CALIBRATION_RESEARCH_COMPLETE"),
    ):
        require((report["status"], report["research_rows"], report["research_dates"],
                 report["small_cohort_excluded_rows"], report["keyed_feature_sha256"],
                 report["model_release"]) == (status, TOTAL, 810, 0, FEATURE_SHA, "BLOCKED"),
                "POLICY_PARENT_SCOPE")
    require(replay["status"] == "V60_VALIDATION_OFFLINE_REPLAY_COMPLETE"
            and replay["label_rebuild"] == "BLOCKED", "POLICY_REPLAY_SCOPE")
    require([item["horizon"] for item in allocation["results"]] == [5, 20]
            and len(calibration["results"]) == 4, "POLICY_HORIZONS")
    affected = index_affected(replay, calendar)
    outputs = []
    for group in allocation["results"]:
        h = group["horizon"]
        models = [m for m in calibration["results"] if m["horizon"] == h]
        require(len(models) == len({m["model"] for m in models}) == 2, "POLICY_CALIBRATION_MODELS")
        require(group["validation_policy"] is None, "UNEXPECTED_PRIOR_POLICY_SELECTION")
        periods = {p: audit_period(group[p + "_window_records"], group[p], models, affected,
                                  calendar, h, year, prefix) for p, prefix, year in PERIODS}
        val, diag = periods["validation"], periods["diagnostic"]
        require((val["scheduled_windows"], val["complete_baseline_windows"],
                 val["baseline_missing_outcome_rows"], diag["scheduled_windows"],
                 diag["baseline_missing_outcome_rows"]) == EXPECTED[h], "POLICY_EXPECTED_WINDOWS")
        blocks = Counter(row["gap_kind"] for data in periods.values()
                         for window in data["windows"] for row in window["affected_rows"])
        require(blocks == EXPECTED_BLOCKS[h], "POLICY_GAP_TYPE_PARITY")
        outputs.append({"horizon": h, **periods, "gap_kind_counts": dict(blocks)})
    require(not affected, "POLICY_UNSCHEDULED_AFFECTED_KEY")
    return {
        "status": "V60_FIXED_SESSION_POLICY_AUDIT_COMPLETE",
        "keyed_feature_sha256": FEATURE_SHA, "calendar_sha256": replay["calendar_sha256"],
        "allocation_report_sha256": ALLOCATION_SHA, "calibration_report_sha256": CALIBRATION_SHA,
        "path_audit_sha256": replay["parent_sha256"], "cohort_counts_verified_per_window": True,
        "complete_cohort_security_keys_independently_replayed": False,
        "publication_vintage_verified": False, "prospective_holdout": False,
        "candidate_policy_approved": False, "outputs": outputs, "label_rebuild": "BLOCKED",
        "labels_written": 0, "approved_training_rows": 0, "model_fit_runs": 0, "http_requests": 0,
        "model_release": "BLOCKED", "trade_authorized": False,
    }


class KeyedCohortAudit:
    """Independently verify the scheduled membership from the owner-local archive."""
    def __init__(self, report, calendar):
        self.report = report
        self.calendar = calendar
        self.index = {day: i for i, day in enumerate(calendar)}
        self.windows = {
            (output["horizon"], window["signal_date"]): window
            for output in report["outputs"] for period, _, _ in PERIODS
            for window in output[period]["windows"]
        }
        self.feature_digest = sha256()
        self.membership = {key: sha256() for key in self.windows}
        self.day_rows = Counter()
        self.missing = defaultdict(set)
        self.previous = None

    def receive(self, market, stock, signal, source, features, outcomes):
        identity = market, stock, signal
        i = self.index[signal]
        require(market in {"twse", "tpex"} and stock not in {"1589", "1808"}
                and (self.previous is None or self.previous < identity)
                and i > 0 and self.calendar[i-1] == source, "POLICY_POINT_IN_TIME_KEY")
        self.previous = identity
        self.day_rows[i] += 1
        update_hash(self.feature_digest, [market, stock, signal, source, features.tolist()])
        for h, outcome in zip(EXPECTED, outcomes, strict=True):
            window = h, signal
            if window in self.windows:
                update_hash(self.membership[window], [h, market, stock, signal, source])
                if not isfinite(outcome):
                    self.missing[window].add((market, stock))

    def finish(self, proof):
        scenario, = (s for s in proof["scenarios"] if s["lag_reference_sessions"] == 1)
        require((scenario["joined_rows"], scenario["common_market_dates"],
                 scenario["either_market_dates"], scenario["keyed_feature_sha256"]) == (TOTAL, 790, 810, FEATURE_SHA)
                and self.feature_digest.hexdigest() == FEATURE_SHA
                and len(self.day_rows) == 810 and sum(self.day_rows.values()) == TOTAL
                and min(self.day_rows.values()) >= 10, "POLICY_KEYED_COHORT_PIN")
        for output in self.report["outputs"]:
            h = output["horizon"]
            for period, _, year in PERIODS:
                windows = output[period]["windows"]
                start = next(i for i, day in enumerate(self.calendar) if day.startswith(year))
                end = max(i for i, day in enumerate(self.calendar) if day.startswith(year)) + 1
                signal_indices = [self.index[w["signal_date"]] for w in windows]
                require(schedule(self.day_rows, start, end, h) == signal_indices, "POLICY_KEYED_SCHEDULE")
                for i, window in zip(signal_indices, windows, strict=True):
                    key = h, window["signal_date"]
                    affected_keys = {(r["market"], r["stock_id"]) for r in window["affected_rows"]}
                    require(self.day_rows[i] == window["cohort_rows_retained"]
                            and self.missing[key] == affected_keys, "POLICY_KEYED_WINDOW_PARITY")
                    window["keyed_membership_sha256"] = self.membership[key].hexdigest()
        self.report["complete_cohort_security_keys_independently_replayed"] = True


def run(root, evidence, calendar_supplement, *, key=None):
    replay = replay_validation(root, evidence, calendar_supplement)
    calendar = load_frozen_calendar(evidence, calendar_supplement)
    allocation = json.loads(pinned(root, ALLOCATION_NAME, ALLOCATION_SHA))
    calibration = json.loads(pinned(root, CALIBRATION_NAME, CALIBRATION_SHA))
    result = audit(allocation, calibration, replay, calendar)
    if key is not None:
        keyed = KeyedCohortAudit(result, calendar)
        proof = join_research_cohort(root, calendar, key, on_lag1=keyed.receive)
        keyed.finish(proof)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("root", "evidence", "calendar-supplement", "output"):
        parser.add_argument("--" + name, type=Path, required=True)
    parser.add_argument("--vault", type=Path, help="Optionally verify full per-window membership with owner-local archive unlock")
    args = parser.parse_args()
    key = None
    if args.vault is not None:
        from scripts.twse_archive_key_vault import load_archive_key_hex
        key = load_archive_key_hex(args.vault)
    try:
        result = run(args.root.absolute(), args.evidence.absolute(), args.calendar_supplement.absolute(), key=key)
    finally:
        del key
    with args.output.open("x", encoding="utf-8") as stream:
        json.dump(result, stream, ensure_ascii=False, indent=2, allow_nan=False)
    summary = {
        **result, "outputs": [{
            **output, **{name: {k: v for k, v in output[name].items() if k != "windows"}
                         for name, _, _ in PERIODS},
        } for output in result["outputs"]],
    }
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
