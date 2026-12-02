"""Replay frozen action evidence against all 57 interior-gap return candidates.
Cash arithmetic is a diagnostic scenario only, not an entitlement or total-return label.
"""
import argparse
from collections import Counter, defaultdict
from decimal import Decimal, localcontext
from fractions import Fraction
import json
from pathlib import Path

from scripts import v62_validation_endpoint_research as v62
from scripts import v63_validation_endpoint_evidence as v63
from scripts.v51_expanded_cash_evidence import frozen_events, collect_expanded, FINAL_HASH
from scripts.v51_cash_action_evidence import reconcile
from scripts.v51_issuer_depth import load_frozen_calendar

CASH = "CASH_DIVIDEND_CANDIDATE"


def select_events(labels, events):
    grouped = defaultdict(list)
    for event in sorted(events):
        grouped[event[:2]].append(event)
    return [[e for e in grouped[row["market"], row["stock_id"]]
             if row["entry_date"] <= e[2] <= row["exit_date"]] for row in labels]


def assess(row, selected, witnesses, entry, exit_bar):
    v62.require(row["training_eligible"] is False and row["total_return"] is None
                and row["return_label"] is None, "UPSTREAM_APPROVAL")
    v62.require(v62.valid_bar(entry) and v62.valid_bar(exit_bar), "ENDPOINT_BAR")
    v62.require(len(set(selected)) == len(selected) and all(
        e[:2] == (row["market"], row["stock_id"])
        and row["entry_date"] <= e[2] <= row["exit_date"] for e in selected), "EVENT_SCOPE")
    with localcontext() as ctx:
        ctx.prec = 34
        raw = Decimal(exit_bar[3]) / Decimal(entry[0]) - Decimal(1)
    v62.require(str(raw) == row["raw_price_return_diagnostic"], "RAW_RETURN_PARITY")
    reasons = []
    if "CORPORATE_ACTION_HALT" in row["gap_categories"]:
        reasons.append("CORPORATE_ACTION_HALT_ECONOMICS_UNRESOLVED")
    if "GAP_CAUSE_UNRESOLVED" in row["reasons"]:
        reasons.append("GAP_CAUSE_UNRESOLVED")
    if any(e[2] == row["entry_date"] for e in selected):
        reasons.append("ENTRY_DAY_ENTITLEMENT_UNVERIFIED")
    if any(e[3] != CASH for e in selected):
        reasons.append("NONCASH_OR_MIXED_EVENT")
    if any(e[3] == CASH and e not in witnesses for e in selected):
        reasons.append("CASH_WITNESS_UNAVAILABLE")
    if len({e[2] for e in selected}) != len(selected):
        reasons.append("SAME_DATE_MULTIPLE_EVENT_TYPES")
    diagnostic = None
    if not selected:
        status = "NO_OBSERVED_EVENT_COVERAGE_UNVERIFIED"
    elif reasons:
        status = "OBSERVED_EVENT_SCENARIO_BLOCKED"
    else:
        amount = sum((witnesses[e] for e in selected), Fraction(0))
        v62.require(amount > 0, "POSITIVE_CASH")
        scenario = (Fraction(exit_bar[3], 10000) + amount) / Fraction(entry[0], 10000) - 1
        diagnostic = {"cash_per_original_share": str(amount),
                      "return_fraction": str(scenario)}
        status = "STRICT_CASH_ARITHMETIC_SCENARIO_ONLY"
    return {"market": row["market"], "stock_id": row["stock_id"],
            "signal_date": row["signal_date"], "horizon": row["horizon"],
            "entry_date": row["entry_date"], "exit_date": row["exit_date"],
            "observed_events": [list(e) for e in selected],
            "known_gap_categories": row["gap_categories"],
            "blocking_reasons": reasons,
            "status": status, "cash_scenario": diagnostic,
            "corporate_action_coverage_verified": False,
            "historical_publication_time_verified": False,
            "cash_entitlement_verified": False,
            "actual_execution_verified": False,
            "total_return": None, "training_eligible": False}


def run(root, evidence, supplement, key):
    upstream = v62.run(root, evidence, supplement, key)
    labels = [row for row in upstream["labels"] if row["raw_price_return_diagnostic"] is not None]
    v62.require(len(labels) == 57, "LABEL_SCOPE")
    queue = v63.coverage(labels)
    v62.require(len(queue) == 234 and sum(len(r["windows"]) for r in queue) == 342,
                "V63_QUEUE_SCOPE")
    calendar = load_frozen_calendar(evidence, supplement)
    events, periods = frozen_events(root, calendar)
    v62.require(len(events) == 8223, "ACTION_SCOPE")
    paths = select_events(labels, events)
    wanted_events = {e for path in paths for e in path}
    candidates, economics = collect_expanded(root, events)
    selected_cash = {e: candidates[e] for e in wanted_events
                     if e[3] == CASH and e in candidates}
    endpoints = {(r["market"], r["stock_id"], r[k])
                 for r in labels for k in ("entry_date", "exit_date")}
    v62.require(len(endpoints) == 108, "ENDPOINT_SCOPE")
    bars = {}

    def read_prices(callback):
        def receive(row):
            callback(row)
            m, s, d, sig = row
            k = m, s, d
            if k in endpoints:
                v62.require(k not in bars, "DUPLICATE_ENDPOINT")
                bars[k] = tuple(map(int, sig.split(",")))
        return v62.verify(root / v62.NAME, key, calendar, v62.BASELINE, on_row=receive)

    strict = []
    proof = reconcile(selected_cash, calendar, read_prices, on_witnesses=strict.extend)
    v62.require(proof["price_footer"]["rows_sha256"] == v62.SNAPSHOT_HASH
                and set(bars) == endpoints, "PINNED_SNAPSHOT")
    witnesses = {}
    for m, s, d, cash, prev, ref in strict:
        e = m, s, d, CASH
        v62.require(e in selected_cash and e not in witnesses and
                    Fraction(prev) - Fraction(ref) == Fraction(cash) > 0, "CASH_WITNESS")
        witnesses[e] = Fraction(cash)
    rows = [assess(r, path, witnesses, bars[r["market"], r["stock_id"], r["entry_date"]],
                   bars[r["market"], r["stock_id"], r["exit_date"]])
            for r, path in zip(labels, paths, strict=True)]
    counts = Counter(r["status"] for r in rows)
    v62.require(sum(counts.values()) == 57, "PATH_CONSERVATION")
    return {"status": "V64_VALIDATION_ACTION_REVIEW_COMPLETE",
            "snapshot_sha256": v62.SNAPSHOT_HASH, "event_identity_sha256": FINAL_HASH,
            "frozen_event_candidates": len(events), "reviewed_labels": len(rows),
            "reviewed_issuer_type_jobs": len(queue), "window_type_checks": 342,
            "unique_overlapping_event_candidates": len(wanted_events),
            "overlap_types": dict(Counter(e[3] for e in wanted_events)),
            "cash_economics_candidates": len(selected_cash),
            "strict_cash_witnesses": len(witnesses),
            "path_counts": dict(counts),
            "blocking_reason_counts": dict(Counter(reason for r in rows for reason in r["blocking_reasons"])),
            "source_period_diagnostics": periods, "economics_diagnostics": economics,
            "cash_witness_sha256": proof["strict_cash_witness_sha256"],
            "no_event_does_not_prove_action_free": True,
            "ex_and_reduction_sources_do_not_prove_all_six_types_covered": True,
            "corporate_action_coverage_verified": False,
            "cash_accrual_not_payment_or_reinvestment": True,
            "cash_entitlement_verified": False, "actual_execution_verified": False,
            "historical_publication_time_verified": False,
            "approved_new_rows": 0, "approved_total_return_rows": 0,
            "approved_training_rows": 0, "label_rebuild": "BLOCKED",
            "model_release": "BLOCKED", "trade_authorized": False,
            "http_requests": 0, "production_neon_writes": 0, "line_messages_sent": 0,
            "labels": rows, "unverified_coverage_queue": queue}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    for name in ("root", "evidence", "calendar-supplement", "vault", "output"):
        p.add_argument("--" + name, type=Path, required=True)
    a = p.parse_args()
    root, output = a.root.absolute(), a.output.absolute()
    v62.require(output.parent == root and output.suffix == ".json"
                and not any(v62._is_reparse(x) or not x.is_dir() or
                            (x / ".git").exists() for x in (root, *root.parents)), "PRIVATE_OUTPUT_PATH")
    from scripts.twse_archive_key_vault import load_archive_key_hex
    key = load_archive_key_hex(a.vault)
    try:
        result = run(root, a.evidence.absolute(), a.calendar_supplement.absolute(), key)
    finally:
        del key
    with output.open("x", encoding="utf-8") as stream:
        json.dump(result, stream, ensure_ascii=False, indent=2, allow_nan=False)
    print(json.dumps({k: v for k, v in result.items()
                      if k not in ("labels", "unverified_coverage_queue", "source_period_diagnostics",
                                   "economics_diagnostics")}, indent=2))


if __name__ == "__main__":
    main()
