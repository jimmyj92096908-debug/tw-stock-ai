"""Fail-closed eligibility inventory for V60's frozen affected validation labels.

No prices, labels, or training rows are produced. Replays original evidence offline.
"""
import argparse
from collections import Counter, defaultdict
import json
from pathlib import Path

from scripts import v60_validation_offline_replay as v60
from scripts.v51_issuer_depth import load_frozen_calendar

CATEGORIES = {"NO_VALID_REGULAR_LOT_BAR", "FULL_DAY_NEWS_HALT",
              "CORPORATE_ACTION_HALT", "REGULATORY_HALT"}


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def inventory(replay, calendar):
    require(replay["status"] == "V60_VALIDATION_OFFLINE_REPLAY_COMPLETE"
            and replay["label_rebuild"] == replay["model_release"] == "BLOCKED"
            and replay["approved_new_rows"] == replay["approved_training_rows"] == 0
            and replay["trade_authorized"] is False, "UPSTREAM_GATE")
    idx = {day: i for i, day in enumerate(calendar)}
    require(len(idx) == len(calendar) and sorted(calendar) == calendar, "CALENDAR")
    require(replay["calendar_sha256"] == v60.digest(json.dumps(
        calendar, separators=(",", ":")).encode()), "CALENDAR_HASH")
    gaps = {}
    for row in replay["gaps"]:
        key = tuple(row[k] for k in ("market", "stock_id", "date"))
        require(key not in gaps and key[0] in {"twse", "tpex"}
                and key[1] not in {"1589", "1808"} and key[2] in idx
                and row["category"] in CATEGORIES
                and row["regular_lot_execution_verified"] is False
                and row["notice_point_in_time_verified"] is False, "GAP_SCOPE")
        gaps[key] = row

    seen = set()
    refs = defaultdict(set)
    edges = set()
    result = []
    for label in replay["affected_validation_windows"]:
        h, market, stock, signal = (label[k] for k in
                                    ("horizon", "market", "stock_id", "signal_date"))
        key = (h, market, stock, signal)
        entry, exit_day = label["entry_date"], label["exit_date"]
        days = label["path_gap_dates"]
        require(key not in seen and type(h) is int and h in {5, 20}
                and all(d in idx for d in (signal, entry, exit_day))
                and idx[entry] == idx[signal] + 1 and idx[exit_day] == idx[signal] + h
                and days and len(set(days)) == len(days)
                and label["return_label"] is None and label["training_eligible"] is False
                and label["score_time_halt_feature"] is None, "LABEL_SCOPE")
        seen.add(key)
        rows = []
        for day in sorted(days):
            gkey = (market, stock, day)
            require(gkey in gaps and idx[entry] <= idx[day] <= idx[exit_day], "PATH_SCOPE")
            refs[gkey].add(key)
            if day in (entry, exit_day):
                edges.add(gkey)
            rows.append(gaps[gkey])
        entry_bad, exit_bad = entry in days, exit_day in days
        require(label["entry_blocked"] is entry_bad and label["exit_blocked"] is exit_bad,
                "ENDPOINT_PARITY")
        categories = sorted({r["category"] for r in rows})
        reasons = ["POINT_IN_TIME_AND_EXECUTION_UNVERIFIED"]
        if entry_bad:
            reasons.append("ENTRY_BAR_UNAVAILABLE")
        if exit_bad:
            reasons.append("EXIT_BAR_UNAVAILABLE")
        if not (entry_bad or exit_bad):
            reasons.append("INTERIOR_GAP_REVIEW")
        if "CORPORATE_ACTION_HALT" in categories:
            reasons.append("CORPORATE_ACTION_TOTAL_RETURN_UNVERIFIED")
        if any(r["cause_unresolved"] for r in rows):
            reasons.append("GAP_CAUSE_UNRESOLVED")
        result.append({**label, "path_gap_dates": sorted(days), "gap_categories": categories,
                       "disposition": "ENDPOINT_BLOCKED" if entry_bad or exit_bad
                       else "INTERIOR_REVIEW_BLOCKED", "reasons": reasons,
                       "corporate_action_adjustment_verified": False,
                       "independent_execution_price_verified": False,
                       "training_eligible": False, "return_label": None})
    require(set(refs) == set(gaps), "GAP_CONSERVATION")
    for key, row in gaps.items():
        listed = [tuple(x) for x in row["affected_labels"]]
        require(len(listed) == len(set(listed)) and set(listed) == refs[key]
                and row["entry_or_exit_key"] is (key in edges), "REVERSE_REFERENCE_PARITY")
    return result


def run(root, evidence, supplement):
    replay = v60.run(root, evidence, supplement)
    calendar = load_frozen_calendar(evidence, supplement)
    rows = inventory(replay, calendar)
    counts = Counter((r["horizon"], r["disposition"]) for r in rows)
    require(dict(counts) == {(5, "ENDPOINT_BLOCKED"): 23,
                             (5, "INTERIOR_REVIEW_BLOCKED"): 20,
                             (20, "ENDPOINT_BLOCKED"): 15,
                             (20, "INTERIOR_REVIEW_BLOCKED"): 37}, "FROZEN_LABEL_COUNTS")
    return {
        "status": "V61_VALIDATION_LABEL_ELIGIBILITY_DRY_RUN_COMPLETE",
        "parent_sha256": replay["parent_sha256"],
        "interval_review_sha256": replay["interval_review_sha256"],
        "calendar_sha256": replay["calendar_sha256"],
        "replay_sha256": v60.digest(json.dumps(replay, sort_keys=True,
                                             separators=(",", ":"), allow_nan=False).encode()),
        "affected_label_count": len(rows),
        "by_horizon": {str(h): {d: counts[h, d] for d in
                       ("ENDPOINT_BLOCKED", "INTERIOR_REVIEW_BLOCKED")} for h in (5, 20)},
        "reason_counts": dict(Counter(reason for row in rows for reason in row["reasons"])),
        "unaffected_windows_not_independently_approved":
            replay["unaffected_validation_windows_from_parent"],
        "labels": rows, "approved_new_rows": 0, "approved_training_rows": 0,
        "label_rebuild": "BLOCKED", "model_release": "BLOCKED",
        "http_requests": 0, "production_neon_writes": 0, "line_messages_sent": 0,
        "trade_authorized": False,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("root", "evidence", "calendar-supplement", "output"):
        parser.add_argument("--" + name, type=Path, required=True)
    args = parser.parse_args()
    result = run(args.root.absolute(), args.evidence.absolute(),
                 args.calendar_supplement.absolute())
    with args.output.open("x", encoding="utf-8") as stream:
        json.dump(result, stream, ensure_ascii=False, indent=2, allow_nan=False)
    print(json.dumps({k: v for k, v in result.items() if k != "labels"}, indent=2))


if __name__ == "__main__":
    main()
