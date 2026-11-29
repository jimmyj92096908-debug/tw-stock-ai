"""Local-only authenticated archive diagnostics. Never fetch or publish prices.

Archive integrity is not historical publication vintage, listing vintage,
corporate action completeness, official calendar coverage or executable fills.
The report deliberately cannot grant backtest or model release approval.
"""
from __future__ import annotations

import argparse
from collections import Counter
from datetime import date, datetime, timezone
from decimal import Decimal
import json
import os
from pathlib import Path
import re

from scripts.twse_neon_private_object_archive import load_verified_research_slice
from scripts.twse_lossless_archive_feasibility import SOURCE

MAX_ARCHIVES = 8
MAX_ROWS = 50_000
MAX_BYTES = 100_000_000
MAX_DIRS = 1000
EXCLUDED = {"1589", "1808"}

def _valid_bar(r):
    p = [r.get(k) for k in ("open", "high", "low", "close")]
    if any(not isinstance(v, Decimal) or not v.is_finite() or v <= 0 for v in p):
        return False
    o, h, l, c = p
    v = r.get("volume")
    return l <= min(o, c) <= max(o, c) <= h and type(v) is int and v >= 0

def _scaled_exact(r):
    # No floating point or silent rounding when bridging to the JS ledger.
    return all(v <= Decimal("100000000") and
               v * 10000 == (v * 10000).to_integral_value()
               for v in (r[k] for k in ("open", "high", "low", "close")))

def audit_rows(batches):
    seen = {}
    dates, stocks = set(), set()
    counts = Counter()
    for rows in batches:
        if not isinstance(rows, list) or not 1 <= len(rows) <= MAX_ROWS:
            raise ValueError("Invalid authenticated slice size")
        for r in rows:
            counts["rows"] += 1
            sid, d = r.get("stock_id"), r.get("trade_date")
            if (r.get("market") != "twse" or r.get("source") != SOURCE
                or not isinstance(sid, str) or not re.fullmatch(r"[1-9]\d{3}", sid)
                or type(d) is not date):
                counts["invalid_identity"] += 1
                continue
            if sid in EXCLUDED:
                counts["excluded_rows"] += 1
                continue
            dates.add(d)
            stocks.add(sid)
            k = (d, sid)
            signature = tuple(r.get(f) for f in ("open","high","low","close","volume","turnover","price_change","transactions"))
            if k in seen:
                counts["duplicate_primary_keys"] += 1
                if seen[k] != signature:
                    counts["conflicting_primary_keys"] += 1
                continue
            seen[k] = signature
            if not _valid_bar(r):
                counts["invalid_ohlcv"] += 1
                continue
            if not _scaled_exact(r):
                counts["unsupported_price_precision"] += 1
                continue
            counts["valid_exact_ohlcv"] += 1
            if r["volume"] == 0:
                counts["zero_volume"] += 1
            retrieved = r.get("retrieved_at")
            if not isinstance(retrieved, datetime) or retrieved.tzinfo is None:
                counts["retrieval_time_missing"] += 1
            elif retrieved.astimezone(timezone.utc).date() > d:
                counts["retrieved_after_trade_date"] += 1
    return {
        **{name: counts[name] for name in (
            "rows","invalid_identity","excluded_rows","duplicate_primary_keys",
            "conflicting_primary_keys","invalid_ohlcv","unsupported_price_precision",
            "valid_exact_ohlcv","zero_volume","retrieval_time_missing","retrieved_after_trade_date")},
        "observed_unique_keys": len(seen),
        "observed_distinct_dates": len(dates),
        "observed_distinct_issuers": len(stocks),
        "observed_start": min(dates).isoformat() if dates else None,
        "observed_end": max(dates).isoformat() if dates else None,
        "historical_calendar_coverage_verified": False,
        "historical_point_in_time_verified": False,
        "historical_listing_universe_verified": False,
        "corporate_action_coverage_verified": False,
        "execution_price_limits_verified": False,
        "approved_execution_rows": 0,
        "approved_total_return_rows": 0,
        "model_release": "BLOCKED",
        "production_neon_writes": 0,
        "line_messages_sent": 0,
        "raw_prices_exported": False,
    }

def discover(root):
    base = Path(root).expanduser().resolve()
    if not base.is_dir():
        raise ValueError("Private archive root unavailable")
    paths = []
    scanned = 0
    truncated = False
    for folder, dirs, names in os.walk(base, followlinks=False):
        scanned += 1
        dirs[:] = sorted(d for d in dirs if d != ".git" and not (Path(folder)/d).is_symlink())
        for name in sorted(names):
            p = Path(folder)/name
            if p.suffix.lower() == ".twseenc" and not p.is_symlink() and p.is_file():
                paths.append(p)
                if len(paths) > MAX_ARCHIVES:
                    return paths[:MAX_ARCHIVES], True
        if scanned >= MAX_DIRS:
            truncated = True
            break
    return paths, truncated

def audit_local(root, *, hex_key):
    paths, truncated = discover(root)
    summary = {"scope": "LOCAL_AUTHENTICATED_TWSE_ARCHIVE_INPUT_AUDIT",
               "archive_candidates_in_bounded_scan": len(paths),
               "scan_truncated": truncated, "authenticated_archives": 0,
               "archive_errors": 0, "key_available": bool(hex_key)}
    batches = []
    if hex_key:
        for p in paths:
            try:
                if p.stat().st_size > MAX_BYTES:
                    raise ValueError("Archive exceeds local audit size limit")
                rows = load_verified_research_slice(p, hex_key=hex_key, max_rows=MAX_ROWS)
                batches.append(rows)
                summary["authenticated_archives"] += 1
            except Exception:
                # Do not disclose archive paths, credentials or raw source data.
                summary["archive_errors"] += 1
    summary.update(audit_rows(batches))
    summary["status"] = ("NO_ARCHIVES_FOUND" if not paths else
                         "KEY_REQUIRED" if not hex_key else
                         "NO_AUTHENTICATED_ARCHIVES" if not batches else
                         "PARTIAL_SOURCE_AUDIT" if truncated or summary["archive_errors"] else
                         "BOUNDED_SOURCE_AUDIT_COMPLETE")
    return summary

def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, required=True)
    a = p.parse_args()
    try:
        result = audit_local(a.root, hex_key=os.getenv("STOCK_ARCHIVE_KEY_HEX", ""))
    except Exception:
        print(json.dumps({"status":"LOCAL_AUDIT_BLOCKED","model_release":"BLOCKED"}))
        return 1
    print(json.dumps(result, ensure_ascii=False, indent=2, allow_nan=False))
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
