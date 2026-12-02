"""Reconstruct raw-price diagnostic outcomes only, never approved total returns.

Read the authenticated local snapshot once and retain only affected paths.
No plaintext bars are exported; no missing prices are imputed.
"""
import argparse
from collections import Counter
from decimal import Decimal, localcontext
from pathlib import Path
import json

from scripts import v61_validation_label_eligibility as v61
from scripts.v51_issuer_depth import load_frozen_calendar
from scripts.v51_research_snapshot import verify, NAME, BASELINE
from scripts.v51_technical_research import SNAPSHOT_HASH
from scripts.v51_continuation_seed import _is_reparse

REPLAY_SHA = "373a2a1d73464a4a77e9c0fa7d205ccd73cae608a480103e0151d48790a7f73d"


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def path_keys(label, calendar, index):
    m, s = label["market"], label["stock_id"]
    a, b = index[label["entry_date"]], index[label["exit_date"]]
    require(a == index[label["signal_date"]] + 1 and
            b == index[label["signal_date"]] + label["horizon"] and
            label["horizon"] in (5, 20), "PATH_HORIZON")
    return [(m, s, d) for d in calendar[a:b+1]]


def valid_bar(bar):
    if bar is None:
        return False
    o, hi, lo, c, volume = bar
    require(all(type(v) is int for v in bar) and
            0 < lo <= min(o, c) <= max(o, c) <= hi and volume >= 0,
            "SNAPSHOT_BAR")
    return volume > 0


def reconstruct(label, keys, bars):
    require(label["return_label"] is None and label["training_eligible"] is False
            and label["score_time_halt_feature"] is None, "UPSTREAM_APPROVAL")
    defects = [k[2] for k in keys if not valid_bar(bars.get(k))]
    require(defects == sorted(label["path_gap_dates"]), "SNAPSHOT_DEFECT_PARITY")
    entry_bad = not valid_bar(bars.get(keys[0]))
    exit_bad = not valid_bar(bars.get(keys[-1]))
    require(label["entry_blocked"] is entry_bad and label["exit_blocked"] is exit_bad,
            "ENDPOINT_PARITY")
    blocked = entry_bad or exit_bad
    require(label["disposition"] == ("ENDPOINT_BLOCKED" if blocked else
            "INTERIOR_REVIEW_BLOCKED"), "DISPOSITION_PARITY")
    diagnostic = None
    if not blocked:
        with localcontext() as ctx:
            ctx.prec = 34
            diagnostic = str(Decimal(bars[keys[-1]][3]) /
                             Decimal(bars[keys[0]][0]) - Decimal(1))
    return {
        **label, "raw_price_return_diagnostic": diagnostic,
        "raw_price_diagnostic_status": "ENDPOINT_UNAVAILABLE" if blocked
        else "SNAPSHOT_ENDPOINT_RATIO_ONLY",
        "independent_endpoint_source_verified": False,
        "total_return": None, "training_eligible": False,
        "feature_point_in_time_verified": False,
        "actual_execution_verified": False,
    }


def run(root, evidence, supplement, key):
    upstream = v61.run(root, evidence, supplement)
    require(upstream["replay_sha256"] == REPLAY_SHA and
            upstream["affected_label_count"] == 95, "PINNED_V61")
    calendar = load_frozen_calendar(evidence, supplement)
    index = {d: i for i, d in enumerate(calendar)}
    labels = upstream["labels"]
    paths = [path_keys(label, calendar, index) for label in labels]
    wanted = {k for path in paths for k in path}
    bars = {}

    def receive(row):
        m, s, d, signature = row
        k = m, s, d
        if k in wanted:
            require(k not in bars, "DUPLICATE_SNAPSHOT_KEY")
            bars[k] = tuple(map(int, signature.split(",")))

    footer = verify(root / NAME, key, calendar, BASELINE, on_row=receive)
    require(footer["rows_sha256"] == SNAPSHOT_HASH, "PINNED_PRICE")
    rows = [reconstruct(label, path, bars) for label, path in zip(labels, paths, strict=True)]
    counts = Counter(r["raw_price_diagnostic_status"] for r in rows)
    require(counts == {"ENDPOINT_UNAVAILABLE": 38, "SNAPSHOT_ENDPOINT_RATIO_ONLY": 57},
            "DIAGNOSTIC_CONSERVATION")
    # Evidence requests are frozen before looking at return values. All 57
    # interior-only candidates need full corporate-action coverage, not just
    # those with a known corporate-action halt.
    plan = {}
    for row in rows:
        if row["raw_price_return_diagnostic"] is None:
            continue
        for role in ("entry", "exit"):
            k = row["market"], row["stock_id"], row[role + "_date"]
            plan.setdefault(k, set()).add(role)
    return {
        "status": "V62_VALIDATION_ENDPOINT_RESEARCH_COMPLETE",
        "replay_sha256": REPLAY_SHA, "snapshot_sha256": SNAPSHOT_HASH,
        "affected_label_count": len(rows), "diagnostic_counts": dict(counts),
        "unique_path_security_sessions": len(wanted),
        "unique_endpoint_evidence_requests": len(plan),
        "endpoint_evidence_plan": [
            {"market": m, "stock_id": s, "date": d, "roles": sorted(roles)}
            for (m, s, d), roles in sorted(plan.items())],
        "full_path_corporate_action_review_required": 57,
        "raw_price_diagnostics_not_total_returns": True,
        "no_label_repairs": True, "no_imputed_prices": True,
        "labels": rows,
        "approved_new_rows": 0, "approved_training_rows": 0,
        "approved_total_return_rows": 0, "label_rebuild": "BLOCKED",
        "model_release": "BLOCKED", "trade_authorized": False,
        "http_requests": 0, "production_neon_writes": 0, "line_messages_sent": 0,
    }


def main():
    p = argparse.ArgumentParser(description=__doc__)
    for name in ("root", "evidence", "calendar-supplement", "vault", "output"):
        p.add_argument("--" + name, type=Path, required=True)
    a = p.parse_args()
    root, output = a.root.absolute(), a.output.absolute()
    require(output.parent == root and output.suffix == ".json"
            and not any(_is_reparse(x) or not x.is_dir() or
                        (x / ".git").exists() for x in (root, *root.parents)),
            "PRIVATE_OUTPUT_PATH")
    from scripts.twse_archive_key_vault import load_archive_key_hex
    key = load_archive_key_hex(a.vault)
    try:
        result = run(root, a.evidence.absolute(), a.calendar_supplement.absolute(), key)
    finally:
        del key
    with output.open("x", encoding="utf-8") as stream:
        json.dump(result, stream, ensure_ascii=False, indent=2, allow_nan=False)
    print(json.dumps({k: v for k, v in result.items()
                      if k not in ("labels", "endpoint_evidence_plan")}, indent=2))


if __name__ == "__main__":
    main()
