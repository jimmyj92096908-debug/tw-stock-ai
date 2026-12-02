"""Offline endpoint price corroboration and corporate-action coverage queue.
No price edits, training approval, network requests or actual-fill assertions.
"""
import argparse
from collections import Counter, defaultdict
from datetime import date
from decimal import Decimal, localcontext
from hashlib import sha256
import json
from pathlib import Path

from scripts import v62_validation_endpoint_research as v62
from scripts import v60_validation_offline_replay as v60
from scripts.v51_calendar_reference_audit import read_file
from scripts.v51_issuer_depth import load_frozen_calendar
from scripts.v51_monthly_gap_review import parse_monthly
from src.official_market_feed import _parse_twse, numeric, nonnegative_int


def scaled_ohlc(values):
    p = tuple(numeric(v) for v in values)
    if len(p) != 4 or any(v is None or v <= 0 for v in p):
        return None
    o, h, l, c = p
    if not l <= min(o, c) <= max(o, c) <= h:
        return None
    with localcontext() as ctx:
        ctx.prec = 60
        scaled = tuple(v * 10000 for v in p)
        if any(v != v.to_integral_value() or v > 10**12 for v in scaled):
            return None
        return tuple(map(int, scaled))


def compare(snapshot, prices, volume, *, shares):
    if prices is None or type(volume) is not int or volume <= 0:
        return "NO_VALID_PRICE_CANDIDATE"
    if tuple(snapshot[:4]) != tuple(prices):
        return "OHLC_MISMATCH"
    if not shares:
        return "OHLC_MATCH_VOLUME_UNIT_UNVERIFIED"
    if snapshot[4] != volume:
        return "OHLC_MATCH_VOLUME_MISMATCH"
    return "OHLCV_MATCH"


def safe_pair(folder, day):
    if not v60.archive_leaf_exists(folder):
        return None
    v62.require(folder.is_dir() and not v62._is_reparse(folder), "CACHE_DIRECTORY")
    body, proof = (folder / (day + suffix) for suffix in
                   (".response.json", ".receipt.json"))
    present = [v60.archive_leaf_exists(p) for p in (body, proof)]
    if not any(present):
        return None
    v62.require(all(present), "CACHE_PAIR_INCOMPLETE")
    raw, receipt_raw = read_file(body), read_file(proof)
    receipt = json.loads(receipt_raw)
    digest = sha256(raw).hexdigest()
    hashes = [receipt[k] for k in ("sha256", "raw_sha256", "response_sha256") if k in receipt]
    v62.require(bool(hashes) and all(h == digest for h in hashes), "CACHE_HASH")
    return raw, {"body_sha256": digest, "receipt_sha256": sha256(receipt_raw).hexdigest()}


def daily(root, market, day):
    folder = root / f"official-{market}-bulk-price-cache"
    if market == "tpex":
        source = v60.daily_evidence(folder, day)
        if source is None:
            return None
        rows, proof = source
        return {s: (scaled_ohlc(v[:4]), nonnegative_int(v[4]), True)
                for s, v in rows.items()}, proof
    pair = safe_pair(folder, day)
    if pair is None:
        return None
    raw, proof = pair
    rows = _parse_twse(json.loads(raw), date.fromisoformat(day))
    by = {}
    for r in rows:
        s = r["stock_id"]
        v62.require(s not in by, "DAILY_DUPLICATE")
        by[s] = (scaled_ohlc([r[k] for k in ("open", "high", "low", "close")]),
                 r["volume"], True)
    return by, proof


def monthly(root, evidence, wanted):
    review = json.loads(v60.pinned(evidence, "validation-gap-evidence-20261202-v3.json", v60.REVIEW_SHA))
    pins = review["input_hashes_sha256"]
    result = {}
    for market, (batch, count) in v60.BATCHES.items():
        for n in range(1, count + 1):
            folder = (root if market == "twse" else evidence) / f"v60-validation-{market}-monthly-{batch}-{n:02}"
            name = folder.name + "/report.json"
            report = json.loads(v60.pinned(folder, "report.json", pins[name]))
            for job, entry in zip(report["selected_jobs"], report["evidence"], strict=True):
                s, m = job["stock_id"], job["month"]
                days = sorted(d for mk, stock, d in wanted if (mk, stock, d[:7]) == (market, s, m))
                if not days:
                    continue
                _, body_hash, receipt_hash = v60.replay_job(folder, market, job, entry)
                stem = f"{market}-{s}-{m}.response.json"
                raw = v60.pinned(folder, stem, body_hash)
                if market == "twse":
                    code, month, rows = parse_monthly(json.loads(raw))
                    v62.require((code, month) == (s, m), "MONTH_IDENTITY")
                    parsed = {d: (v[:4], v[4], True) if v else (None, None, True)
                              for d, v in rows.items()}
                else:
                    inspected = v60.tpex.inspect(raw, {**job, "dates": days})
                    shares = inspected["reported_volume_unit_field"] == "成交股數"
                    parsed = {}
                    for d, outcome in inspected["outcomes"].items():
                        v = outcome.get("raw_row")
                        if v is not None:
                            parsed[d] = (scaled_ohlc(v[3:7]), nonnegative_int(v[1]), shares)
                for d in days:
                    k = market, s, d
                    v62.require(k not in result, "MONTH_DUPLICATE")
                    result[k] = (parsed.get(d), {"body_sha256": body_hash, "receipt_sha256": receipt_hash})
    return result


def observation(source, snapshot):
    if source is None:
        return {"status": "ARCHIVE_UNAVAILABLE"}
    row, proof = source
    if row is None:
        return {**proof, "status": "NO_ROW"}
    prices, volume, shares = row
    return {**proof, "status": compare(snapshot, prices, volume, shares=shares),
            "source_volume_in_shares": shares}


def coverage(rows):
    by = defaultdict(set)
    for row in rows:
        if row["raw_price_return_diagnostic"] is None:
            continue
        for kind in ("cash_dividend", "stock_dividend", "capital_reduction",
                     "split_or_denomination", "rights_issue", "merger_or_other"):
            by[row["market"], row["stock_id"], kind].add(
                (row["entry_date"], row["exit_date"], row["signal_date"], row["horizon"]))
    return [{"market": m, "stock_id": s, "event_type": kind,
             "windows": [{"entry_date": a, "exit_date": b, "signal_date": d, "horizon": h}
                         for a, b, d, h in sorted(windows)],
             "coverage_verified": False}
            for (m, s, kind), windows in sorted(by.items())]


def run(root, evidence, supplement, key):
    upstream = v62.run(root, evidence, supplement, key)
    wanted = {(r["market"], r["stock_id"], r["date"])
              for r in upstream["endpoint_evidence_plan"]}
    v62.require(len(wanted) == 108 and upstream["unique_path_security_sessions"] == 1060,
                "ENDPOINT_SCOPE")
    cal = load_frozen_calendar(evidence, supplement)
    bars = {}

    def receive(row):
        m, s, d, sig = row
        if (m, s, d) in wanted:
            bars[m, s, d] = tuple(map(int, sig.split(",")))

    footer = v62.verify(root / v62.NAME, key, cal, v62.BASELINE, on_row=receive)
    v62.require(footer["rows_sha256"] == v62.SNAPSHOT_HASH and set(bars) == wanted
                and all(v62.valid_bar(b) for b in bars.values()), "SNAPSHOT_ENDPOINTS")
    months = monthly(root, evidence, wanted)
    daily_cache = {}
    result = []
    for m, s, d in sorted(wanted):
        if (m, d) not in daily_cache:
            try:
                daily_cache[m, d] = daily(root, m, d)
            except (ValueError, TypeError, KeyError, OSError, ArithmeticError):
                daily_cache[m, d] = "BLOCKED"
        source = daily_cache[m, d]
        daily_row = ({"status": "CACHE_PAIR_BLOCKED"} if source == "BLOCKED" else
                     observation((source[0].get(s), source[1]) if source else None, bars[m, s, d]))
        month_row = observation(months.get((m, s, d)), bars[m, s, d])
        result.append({"market": m, "stock_id": s, "date": d,
                       "daily": daily_row, "monthly": month_row,
                       "official_endpoint_approved": False})
    queue = coverage(upstream["labels"])
    v62.require(sum(len(r["windows"]) for r in queue) == 57 * 6, "ACTION_QUEUE_SCOPE")
    return {"status": "V63_VALIDATION_ENDPOINT_EVIDENCE_COMPLETE",
            "snapshot_sha256": v62.SNAPSHOT_HASH, "endpoint_count": len(result),
            "daily_counts": dict(Counter(r["daily"]["status"] for r in result)),
            "monthly_counts": dict(Counter(r["monthly"]["status"] for r in result)),
            "corporate_action_label_count": 57,
            "corporate_action_issuer_type_jobs": len(queue),
            "corporate_action_window_type_checks": 57 * 6,
            "endpoint_evidence": result, "corporate_action_queue": queue,
            "cache_hash_match_not_source_authentication": True,
            "cache_independence_verified": False, "historical_publication_time_verified": False,
            "actual_execution_verified": False, "approved_new_rows": 0,
            "approved_training_rows": 0, "approved_total_return_rows": 0,
            "label_rebuild": "BLOCKED", "model_release": "BLOCKED", "trade_authorized": False,
            "http_requests": 0, "production_neon_writes": 0, "line_messages_sent": 0}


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
                      if k not in ("endpoint_evidence", "corporate_action_queue")}, indent=2))


if __name__ == "__main__":
    main()
