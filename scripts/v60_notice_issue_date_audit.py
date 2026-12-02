"""Audit issued dates for frozen halt evidence without admitting signal-time inputs."""
import argparse
from collections import Counter
import json
from html import unescape
from pathlib import Path
import re

from scripts.v60_validation_offline_replay import pinned, require, run as replay_validation
from src.official_market_feed import official_date


DISPATCHES = {
    "11400059971": ("3290", "2025-07-30", "2025-08-14", "2025-08-22", "2025-08-25"),
    "11402009711": ("5481", "2025-05-16", "2025-05-20", None, None),
    "11402014991": ("5481", "2025-07-01", "2025-07-03", None, None),
}


def document_issue_date(raw, number, stock):
    text = re.sub(r"\s+", "", unescape(re.sub(r"<[^>]*>", "", raw.decode("utf-8-sig"))))
    dates = re.findall(r"發文日期[：:]中華民國(\d{3}年\d{1,2}月\d{1,2}日)發文字號[：:]證櫃監字第"
                       + re.escape(number) + "號", text)
    require(len(dates) == 1 and re.search(
        r"(?:股票|證券)代號[：:]" + re.escape(stock) + r"(?!\d)", text), "NOTICE_DISPATCH_IDENTITY")
    return official_date(dates[0]).isoformat()


def issued_relative_to(issue, cutoff):
    if issue < cutoff:
        return "ISSUED_EARLIER_PUBLICATION_TIME_UNVERIFIED"
    if issue == cutoff:
        return "ISSUED_SAME_DAY_TIME_ORDER_UNVERIFIED"
    return "ISSUED_AFTER_CUTOFF"


def dispatches_for_gap(stock, day, interval, docs):
    return [doc for doc in docs.values() if doc["stock_id"] == stock
            and doc["source_file"] in interval["sources"]
            and doc["issued_date"] <= day and doc["effective_from"] <= day
            and (doc["effective_through"] is None or day <= doc["effective_through"])]


def audit(evidence, replay):
    gaps = replay["gaps"]
    require(replay["status"] == "V60_VALIDATION_OFFLINE_REPLAY_COMPLETE"
            and len(gaps) == 137 and sum(g["entry_or_exit_key"] for g in gaps) == 34,
            "NOTICE_TIMING_SCOPE")
    labels = {(r["horizon"], r["market"], r["stock_id"], r["signal_date"]): r
              for r in replay["affected_validation_windows"]}
    hashes = {name: sha for row in gaps for name, sha in row["notice_sha256s"].items()}
    documents = {}
    for number, (stock, expected, start, through, resume) in DISPATCHES.items():
        name = f"tpex-{number}.html"
        issue = document_issue_date(pinned(evidence, name, hashes[name]), number, stock)
        require(issue == expected and issue < start, "NOTICE_DISPATCH_DATE_PIN")
        documents[number] = {
            "dispatch_number": number, "stock_id": stock, "source_file": name,
            "issued_date": issue, "effective_from": start, "effective_through": through,
            "resume_date": resume, "sha256": hashes[name], "public_release_timestamp": None,
        }

    rows = []
    unresolved = {}
    counts, edge_counts = Counter(), Counter()
    label_timing = {}
    for row in gaps:
        market, stock, day = (row[k] for k in ("market", "stock_id", "date"))
        interval = row["notice_interval"]
        matches = (dispatches_for_gap(stock, day, interval, documents)
                   if market == "tpex" and interval else [])
        if matches:
            doc = max(matches, key=lambda d: d["effective_from"])
            category = "ARCHIVED_ORIGINAL_DISPATCH_WITH_ISSUE_DATE"
            windows = []
            for label in row["affected_labels"]:
                key = tuple(label)
                record = labels[key]
                timing = {
                    "horizon": key[0], "market": market, "stock_id": stock, "signal_date": key[3],
                    "planned_entry_date": record["entry_date"], "planned_exit_date": record["exit_date"],
                    "relative_to_signal": issued_relative_to(doc["issued_date"], key[3]),
                    "relative_to_planned_entry": issued_relative_to(doc["issued_date"], record["entry_date"]),
                }
                windows.append(timing)
                label_timing[key, doc["dispatch_number"]] = timing
            rows.append({
                "market": market, "stock_id": stock, "date": day, "entry_or_exit_key": row["entry_or_exit_key"],
                "dispatch_number": doc["dispatch_number"], "issued_date": doc["issued_date"],
                "affected_windows": windows, "signal_time_use_approved": False,
            })
        elif interval is not None:
            category = "OFFICIAL_EFFECTIVE_DATES_ONLY_NO_ARCHIVED_DISPATCH_ISSUE_DATE"
            start = interval["start_inclusive"]
            kind = interval["kind"]
            key = market, stock, start, kind
            entry = unresolved.setdefault(key, {
                "market": market, "stock_id": stock, "effective_from": start, "kind": kind,
                "gap_dates": [], "entry_or_exit_dates": [],
            })
            entry["gap_dates"].append(day)
            if row["entry_or_exit_key"]:
                entry["entry_or_exit_dates"].append(day)
        else:
            category = "NO_HALT_EVIDENCE"
        counts[category] += 1
        if row["entry_or_exit_key"]:
            edge_counts[category] += 1
    require(len(rows) == 25 and sum(counts.values()) == 137 and sum(edge_counts.values()) == 34
            and len({key for key, _ in label_timing}) == 4, "NOTICE_TIMING_CONSERVATION")
    queue = sorted(unresolved.values(), key=lambda r: (
        -len(r["entry_or_exit_dates"]), r["market"], r["stock_id"], r["effective_from"],
    ))
    return {
        "status": "V60_NOTICE_ISSUE_DATE_AUDIT_COMPLETE",
        "parent_sha256": replay["parent_sha256"], "calendar_sha256": replay["calendar_sha256"],
        "gap_timing_counts": dict(counts), "edge_timing_counts": dict(edge_counts),
        "dated_dispatches": list(documents.values()),
        "affected_windows_with_dated_dispatch": list(label_timing.values()),
        "gap_keys_with_dated_dispatch": rows, "remaining_original_notice_queue": queue,
        "historical_publication_timestamps_verified": 0, "signal_time_inputs_approved": 0,
        "approved_new_rows": 0, "label_rebuild": "BLOCKED", "model_release": "BLOCKED",
        "http_requests": 0, "trade_authorized": False,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("root", "evidence", "calendar-supplement", "output"):
        parser.add_argument("--" + name, type=Path, required=True)
    args = parser.parse_args()
    evidence = args.evidence.absolute()
    replay = replay_validation(args.root.absolute(), evidence, args.calendar_supplement.absolute())
    result = audit(evidence, replay)
    with args.output.open("x", encoding="utf-8") as stream:
        json.dump(result, stream, ensure_ascii=False, indent=2, allow_nan=False)
    print(json.dumps({k: v for k, v in result.items() if k not in (
        "gap_keys_with_dated_dispatch", "remaining_original_notice_queue",
    )}, indent=2, ensure_ascii=True))


if __name__ == "__main__":
    main()
