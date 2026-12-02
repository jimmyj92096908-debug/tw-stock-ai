"""Focused reduction/denomination evidence replay; no inferred share or cash terms."""
import argparse
from collections import Counter, defaultdict
from hashlib import sha256
import json
from pathlib import Path
from scripts import v60_validation_offline_replay as v60
from scripts import v62_validation_endpoint_research as v62
from scripts import v64_validation_action_review as v64
from scripts.v51_expanded_cash_evidence import frozen_events, collect_expanded
from scripts.v51_issuer_depth import load_frozen_calendar

def identity(row):
    return tuple(row[k] for k in ("market", "stock_id", "signal_date", "horizon"))

def focus(labels, gaps):
    by = defaultdict(list)
    for g in gaps:
        if g["category"] == "CORPORATE_ACTION_HALT":
            by[g["market"], g["stock_id"]].append(g)
    out = []
    for r in labels:
        relevant = [g for g in by[r["market"], r["stock_id"]]
                    if r["entry_date"] <= g["date"] <= r["exit_date"]]
        if not relevant and not r["observed_events"]:
            continue
        v62.require(r["training_eligible"] is False and r["total_return"] is None, "APPROVAL")
        notices = {}
        for g in relevant:
            interval = g["notice_interval"]
            v62.require(interval is not None, "MISSING_INTERVAL")
            token = json.dumps(interval, sort_keys=True)
            notices[token] = {"interval": interval, "source_hashes": g["notice_sha256s"]}
        out.append({**{k: r[k] for k in ("market", "stock_id", "signal_date", "horizon",
                        "entry_date", "exit_date", "observed_events")},
                    "halt_dates": sorted(g["date"] for g in relevant),
                    "notices": list(notices.values()),
                    "share_cash_terms_verified": False, "approved_total_return": None})
    v62.require(len({identity(r) for r in out}) == len(out), "DUPLICATE_PATH")
    return out

def raw_evidence(rows, wanted):
    result = []
    for e in sorted(wanted):
        variants = sorted(rows.get(e, set()))
        result.append({"event": list(e), "raw_table_rows": [json.loads(x) for x in variants],
                       "raw_row_count": len(variants),
                       "status": "RAW_FIELDS_REVIEW_REQUIRED" if variants else "NO_STRICT_RAW_ROW",
                       "economic_terms_verified": False})
    return result

def run(root, evidence, supplement, key):
    prior = v64.run(root, evidence, supplement, key)
    v62.require(prior["path_counts"] == {"NO_OBSERVED_EVENT_COVERAGE_UNVERIFIED": 53,
                "OBSERVED_EVENT_SCENARIO_BLOCKED": 4}
                and prior["blocking_reason_counts"] == {"GAP_CAUSE_UNRESOLVED": 23,
                "CORPORATE_ACTION_HALT_ECONOMICS_UNRESOLVED": 7,
                "NONCASH_OR_MIXED_EVENT": 4}, "V64_SCOPE")
    replay = v60.run(root, evidence, supplement)
    targets = focus(prior["labels"], replay["gaps"])
    wanted = {tuple(e) for r in targets for e in r["observed_events"]}
    v62.require(len(wanted) == 4 and all(e[3] == "CAPITAL_REDUCTION" for e in wanted)
                and sum(bool(r["halt_dates"]) for r in targets) == 7, "REDUCTION_SCOPE")
    calendar = load_frozen_calendar(evidence, supplement)
    events, _ = frozen_events(root, calendar)
    v62.require(wanted <= set(events), "EVENT_IDENTITY")
    rows = defaultdict(set)
    def capture(e, row):
        if e in wanted:
            rows[e].add(json.dumps(row, ensure_ascii=False, sort_keys=True, allow_nan=False))
    collect_expanded(root, events, on_action_row=capture)
    raw = raw_evidence(rows, wanted)
    # The notices are independently anchored to the reviewed interval. Keep the
    # raw published fields unchanged; never infer shares from a reference-price ratio.
    review = json.loads(v60.pinned(evidence, "validation-gap-evidence-20261202-v3.json", v60.REVIEW_SHA))
    notices = {}
    for r in targets:
        for n in r["notices"]:
            for name, h in n["source_hashes"].items():
                v62.require(review["input_hashes_sha256"][name] == h, "NOTICE_HASH")
                if name not in notices:
                    body = v60.pinned(evidence, name, h)
                    notices[name] = {"sha256": sha256(body).hexdigest(), "bytes": len(body)}
    return {"status": "V65_REDUCTION_ECONOMICS_EVIDENCE_COMPLETE",
            "reviewed_halt_paths": 7, "focused_path_count": len(targets),
            "reduction_events": len(raw), "event_row_counts": dict(Counter(r["status"] for r in raw)),
            "notice_files_reverified": len(notices), "notice_sources": notices,
            "focused_paths": targets, "reduction_raw_evidence": raw,
            "share_exchange_ratio_not_inferred": True, "cash_refund_not_inferred": True,
            "corporate_action_coverage_verified": False,
            "approved_total_return_rows": 0, "approved_training_rows": 0,
            "model_fit_runs": 0, "model_release": "BLOCKED", "label_rebuild": "BLOCKED",
            "trade_authorized": False, "http_requests": 0,
            "production_neon_writes": 0, "line_messages_sent": 0}

def main():
    p = argparse.ArgumentParser(description=__doc__)
    for name in ("root","evidence","calendar-supplement","vault","output"):
        p.add_argument("--"+name, type=Path, required=True)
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
    print(json.dumps(result, ensure_ascii=True, indent=2, allow_nan=False))

if __name__ == "__main__":
    main()
