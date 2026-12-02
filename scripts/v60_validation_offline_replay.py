"""Replay the frozen V60 validation gaps from archived evidence, entirely offline."""
import argparse
from collections import Counter
from datetime import datetime
from functools import lru_cache
from hashlib import sha256
from html import unescape
import json
from pathlib import Path
import re

from scripts import v60_tpex_monthly_pilot as tpex
from scripts import v60_validation_monthly_pilot as twse
from scripts.v51_continuation_seed import _is_reparse
from scripts.v51_issuer_depth import load_frozen_calendar
from scripts.v51_monthly_gap_review import review
from scripts.v60_action_gap_replay import read
from scripts.v60_validation_gap_plan import collect
from src.official_market_feed import nonnegative_int, official_date
from src.tpex_dated_bulk_canary import ENDPOINT as TPEX_DAILY_URL, clean_field


REVIEW_SHA = "25a6a1a922cc46416759d1364de60bf9d63f3b6a3bdd36ec4b419f78397e65e9"
PARENT_NAME = "v60-validation-label-audit-20261202.json"
BATCHES = {"twse": ("pilot", 2), "tpex": ("resume", 3)}
CACHE_STATUS = "unpriced_or_invalid_row"


def digest(raw):
    return sha256(raw).hexdigest()


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def pinned(folder, name, expected):
    require(not _is_reparse(folder) and folder.is_dir(), f"ARCHIVE_FOLDER: {folder}")
    raw = read(folder, folder / name, 2_000_000)
    require(digest(raw) == expected, f"SOURCE_HASH: {folder / name}")
    return raw


def replay_job(folder, market, job, entry):
    stock, month = job["stock_id"], job["month"]
    stem = f"{market}-{stock}-{month}"
    receipt = entry["receipt"]
    raw = pinned(folder, stem + ".response.json", receipt["raw_sha256"])
    receipt_raw = read(folder, folder / (stem + ".receipt.json"), 16384)
    require(json.loads(receipt_raw) == receipt, f"RECEIPT_PARITY: {stem}")
    stamp = datetime.fromisoformat(receipt["captured_at_utc"])
    require(stamp.utcoffset() is not None and receipt["size"] == len(raw)
            and receipt["parent_report_sha256"] == twse.PARENT_SHA, f"RECEIPT_SCOPE: {stem}")
    if market == "tpex":
        require(receipt["source"] == tpex.URL and receipt["params"] == tpex.params(job),
                f"RECEIPT_QUERY: {stem}")
        inspection = tpex.inspect(raw, job)
        replayed = (stock, month) == ("5481", "2025-06")
        require(not replayed or digest(raw) == tpex.PARTIAL_BODY_SHA, "TPEx_PILOT_HASH")
        expected = {**job, "receipt": receipt, "replayed_partial": replayed, **inspection}
    else:
        require(receipt["source_url"] == twse.URL and receipt["stock_id"] == stock
                and receipt["month"] == month and receipt["params"] ==
                {"response": "json", "date": month.replace("-", "") + "01", "stockNo": stock},
                f"RECEIPT_QUERY: {stem}")
        inspection = {"outcomes": twse.inspect(raw, job)}
        expected = {**job, "receipt": receipt, **inspection}
    require(entry == expected, f"RAW_REPLAY_PARITY: {stem}")
    return inspection, digest(raw), digest(receipt_raw)


def monthly_evidence(root, evidence, groups, refs, edges, pins):
    result = {}
    for market, (batch, count) in BATCHES.items():
        parser = twse if market == "twse" else tpex
        expected = {(j["stock_id"], j["month"]): j for j in parser.targets(groups, refs, edges)}
        for n in range(1, count + 1):
            folder = (root if market == "twse" else evidence) / f"v60-validation-{market}-monthly-{batch}-{n:02}"
            report_sha = pins[f"{folder.name}/report.json"]
            report = json.loads(pinned(folder, "report.json", report_sha))
            jobs = report["selected_jobs"]
            require(report["status"].endswith("_COMPLETE")
                    and report["parent_report_sha256"] == twse.PARENT_SHA
                    and len(jobs) == len(report["evidence"]), f"BATCH_SCOPE: {folder.name}")
            for job, entry in zip(jobs, report["evidence"], strict=True):
                stock = job["stock_id"]
                require(expected.pop((stock, job["month"]), None) == job, "ISSUER_MONTH_KEY")
                inspection, body_sha, receipt_sha = replay_job(folder, market, job, entry)
                for day, outcome in inspection["outcomes"].items():
                    result[market, stock, day] = {
                        **outcome, "body_sha256": body_sha, "receipt_sha256": receipt_sha,
                        "report_sha256": report_sha,
                        "reported_volume_unit": inspection.get("reported_volume_unit_field"),
                    }
            for job in report.get("cached_jobs", []):
                require(market == "twse", "CACHE_MARKET")
                stock, month = job["stock_id"], job["month"]
                base = expected.pop((stock, month))
                require(all(job[k] == v for k, v in base.items()), "CACHE_ISSUER_MONTH_KEY")
                cache = {}

                def capture(s, m, outcomes, hashes):
                    cache[s, m] = outcomes, hashes

                review({(market, day): {stock} for day in job["dates"]}, root, on_sources=capture)
                outcomes, hashes = cache[stock, month]
                require(outcomes == job["cache_outcomes"] and len(hashes) == job["matched_payloads"]
                        and set(outcomes.values()) == {CACHE_STATUS}, "CACHE_REPLAY_PARITY")
                for day in outcomes:
                    result[market, stock, day] = {
                        "status": CACHE_STATUS, "body_sha256s": hashes, "report_sha256": report_sha,
                    }
        require(not expected, f"MISSING_ISSUER_MONTH: {market}")
    require(result.keys() == refs.keys(), "MONTHLY_KEY_CONSERVATION")
    return result



DAILY_TITLE = "上櫃股票每日收盤行情(不含定價)"
DAILY_CATEGORY = "所有證券(不含權證、牛熊證)"
DAILY_FIELDS = ("代號", "開盤", "最高", "最低", "收盤", "成交股數", "成交筆數")


def daily_table(raw, day):
    doc = json.loads(raw)
    table, = doc["tables"]
    rows = table["data"]
    fields = tuple(map(clean_field, table["fields"]))
    require(doc["stat"] == "ok" and doc["date"] == day.replace("-", "")
            and table["date"] == roc(day) and table["title"] == DAILY_TITLE
            and table["category"] == DAILY_CATEGORY and table["totalCount"] == len(rows)
            and len(set(fields)) == len(fields) and set(DAILY_FIELDS) <= set(fields),
            "TPEx_DAILY_IDENTITY")
    require(all(len(row) == len(fields) for row in rows), "TPEx_DAILY_ROW_WIDTH")
    code, *indexes = (fields.index(name) for name in DAILY_FIELDS)
    result = {row[code]: [row[i] for i in indexes] for row in rows}
    require(len(result) == len(rows), "TPEx_DAILY_DUPLICATE_SECURITY")
    return result


def archive_leaf_exists(path):
    try:
        path.lstat()
    except FileNotFoundError:
        return False
    return True


def daily_evidence(folder, day):
    if not archive_leaf_exists(folder):
        return None
    require(folder.is_dir() and not _is_reparse(folder), "TPEx_DAILY_CACHE_PATH")
    leaf = folder / (day + ".receipt.json")
    body = folder / (day + ".response.json")
    if not any(map(archive_leaf_exists, (leaf, body))):
        return None
    require(all(map(archive_leaf_exists, (leaf, body))), "TPEx_DAILY_PAIR_INCOMPLETE")
    receipt_raw = read(folder, leaf, 16384)
    receipt = json.loads(receipt_raw)
    require(receipt["date"] == day and receipt["source"] == TPEX_DAILY_URL and receipt["params"]
            == {"date": day.replace("-", "/"), "type": "EW", "response": "json"},
            "TPEx_DAILY_QUERY")
    raw = pinned(folder, body.name, receipt["response_sha256"])
    return daily_table(raw, day), {
        "source": TPEX_DAILY_URL, "date": day, "source_table": DAILY_TITLE,
        "body_sha256": digest(raw), "receipt_sha256": digest(receipt_raw),
    }


def daily_observation(source, stock):
    if source is None:
        return {"status": "DAILY_ARCHIVE_UNAVAILABLE"}
    rows, proof = source
    if stock not in rows:
        return {**proof, "status": "DAILY_NO_ROW"}
    ohlc = rows[stock][:4]
    volume, trades = map(nonnegative_int, rows[stock][4:])
    return {
        **proof, "status": "DAILY_ZERO_TOTALS_NO_OHLC"
        if volume == trades == 0 and all(re.fullmatch(r"-+", p.strip()) for p in ohlc)
        else "DAILY_ROW_REVIEW",
        "raw_ohlc": ohlc, "reported_shares": volume, "reported_trade_count": trades,
    }

def notice_category(interval, day, sessions):
    start = interval["start_inclusive"]
    resume = interval.get("resume_exclusive")
    through = interval.get("confirmed_through_inclusive")
    require(start in sessions and (resume is None) != (through is None), "NOTICE_START_OR_END")
    require((resume in sessions and start < resume and start <= day < resume)
            if resume is not None else (through in sessions and start <= day <= through),
            "NOTICE_INTERVAL")
    return {
        "CAPITAL_REDUCTION": "CORPORATE_ACTION_HALT",
        "DENOMINATION_CHANGE": "CORPORATE_ACTION_HALT",
        "REGULATORY_STOP": "REGULATORY_HALT",
        "FULL_DAY_NEWS_HALT": "FULL_DAY_NEWS_HALT",
    }[interval["kind"]]



def roc(day):
    year, month, date = map(int, day.split("-"))
    return f"{year - 1911}/{month:02}/{date:02}"


def verify_notice(sources, interval, market, stock):
    start = interval["start_inclusive"]
    resume = interval.get("resume_exclusive")
    kind = interval["kind"]
    if kind == "CAPITAL_REDUCTION" and market == "twse":
        summary = json.loads(sources["twse-2025-reduction.json"])
        detail = json.loads(sources[f"twse-reduction-{stock}.json"])
        require(summary["stat"] == detail["stat"] == "OK"
                and detail["fields"][2] == "\u505c\u6b62\u8cb7\u8ce3\u65e5\u671f\uff1a"
                and len(detail["data"]) == 1
                and detail["data"][0][0].strip() == stock
                and official_date(detail["data"][0][2]).isoformat() == start
                and sum(row[1] == stock and row[0] == roc(resume) for row in summary["data"]) == 1,
                "TWSE_REDUCTION_ANCHOR")
    elif kind == "DENOMINATION_CHANGE":
        doc = json.loads(sources["twse-2025-denomination-confirmed.json"])
        identity = ",".join((stock, start.replace("-", ""), resume.replace("-", "")))
        require(market == "twse" and doc["stat"] == "OK" and sum(
            row[1] == stock and row[0] == roc(resume) and row[8] == identity for row in doc["data"]
        ) == 1, "TWSE_DENOMINATION_ANCHOR")
    elif kind == "FULL_DAY_NEWS_HALT":
        doc = json.loads(sources[f"{market}-2025-trading-halts.json"])
        if market == "twse":
            matched = doc["stat"] == "OK" and sum(
                row[1] == stock and row[3:7] == [roc(start), "8:00", roc(resume), "8:00"]
                for row in doc["data"]
            ) == 1
        else:
            table, = doc["tables"]
            rows = [row for row in table["data"] if row[2] == stock]
            matched = doc["stat"] == "ok" and table["date"] == "2025" and all(
                sum(row[i:i + 2] == [roc(day), "8:00"] for row in rows) == 1
                for i, day in ((4, start), (6, resume))
            )
        require(matched, "NEWS_HALT_ANCHOR")
    else:
        through = interval["confirmed_through_inclusive"]

        def matches(doc_id, tokens):
            html = sources[f"tpex-{doc_id}.html"].decode("utf-8")
            text = re.sub(r"\s+", "", unescape(re.sub(r"<[^>]*>", "", html)))
            return all(token in text for token in (doc_id, stock, *tokens))

        require(market == "tpex", "TPEx_NOTICE_MARKET")
        if kind == "REGULATORY_STOP":
            require((stock, start, through) == ("5481", "2025-05-20", "2025-07-03")
                    and matches("11402009711", ("114\u5e745\u670820\u65e5",))
                    and matches("11402014991", ("114\u5e745\u670820\u65e5", "114\u5e747\u67083\u65e5")),
                    "TPEx_REGULATORY_ANCHOR")
        else:
            require((stock, start, through) == ("3290", "2025-08-14", "2025-08-22")
                    and matches("11400059971", (
                        "114\u5e748\u670814\u65e5\u81f3114\u5e748\u670822\u65e5", "114\u5e748\u670825\u65e5",
                    )), "TPEx_REDUCTION_ANCHOR")

def classify(quote, notice):
    status = quote["status"]
    require(status in {"NO_ROW", "UNPRICED_OR_ZERO_VOLUME", CACHE_STATUS}, "UNEXPECTED_MONTHLY_OUTCOME")
    raw = quote.get("raw_row")
    observations = {}
    if raw is not None:
        observations = {
            "reported_volume": nonnegative_int(raw[1]),
            "reported_trade_count": nonnegative_int(raw[8]),
            "raw_ohlc": raw[3:7],
        }
    # Keep monthly trade-count evidence visible even when a halt interval overlaps.
    category = notice or {
        "NO_ROW": "NO_MONTHLY_ROW",
        "UNPRICED_OR_ZERO_VOLUME": "NO_VALID_REGULAR_LOT_BAR",
        CACHE_STATUS: "NO_VALID_REGULAR_LOT_BAR",
    }[status]
    return category, observations


def diagnostic_policy(report, gaps, calendar):
    """Preserve every affected window at its original horizon and execution dates."""
    following = dict(zip(calendar, calendar[1:]))
    result = []
    for group in report["results"]:
        horizon = group["horizon"]
        for label in group["records"]:
            market, stock, signal, exit_day = (
                label[k] for k in ("market", "stock_id", "signal_date", "exit_date")
            )
            entry_day = following[signal]
            defects = [gaps[market, stock, defect["date"]] for defect in label["defects"]]
            entry_blocked = any(row["date"] == entry_day for row in defects)
            exit_blocked = any(row["date"] == exit_day for row in defects)
            result.append({
                "horizon": horizon, "market": market, "stock_id": stock, "signal_date": signal,
                "entry_date": entry_day, "exit_date": exit_day, "entry_blocked": entry_blocked,
                "exit_blocked": exit_blocked, "return_label": None, "training_eligible": False,
                "score_time_halt_feature": None, "path_gap_dates": [row["date"] for row in defects],
            })
    return result


def run(root, evidence, supplement):
    require(all(p.is_dir() and not _is_reparse(p)
                for folder in (root, evidence, supplement) for p in (folder, *folder.parents)), "REPLAY_PATH")
    review_doc = json.loads(pinned(evidence, "validation-gap-evidence-20261202-v3.json", REVIEW_SHA))
    pins = review_doc["input_hashes_sha256"]
    report = json.loads(pinned(evidence, PARENT_NAME, twse.PARENT_SHA))
    calendar = load_frozen_calendar(evidence, supplement)
    groups, refs, edges = collect(report, calendar)
    require((len(refs), len(edges)) == (137, 34), "FROZEN_SCOPE")
    quotes = monthly_evidence(root, evidence, groups, refs, edges, pins)
    sessions = set(calendar)

    @lru_cache(maxsize=None)
    def notice_body(name):
        return pinned(evidence, name, pins[name])

    @lru_cache(maxsize=None)
    def tpex_daily(day):
        return daily_evidence(root / "official-tpex-bulk-price-cache", day)

    gaps = {}
    for item in review_doc["gaps"]:
        key = market, stock, day = tuple(item[k] for k in ("market", "stock_id", "date"))
        require(key in refs and key not in gaps and item["edge"] is (key in edges), "NOTICE_KEY_PARITY")
        quote = quotes[key]
        require(quote["status"] == item["monthly_quote"]["status"], "MONTHLY_REVIEW_PARITY")
        interval = item["halt_evidence"]
        notice = notice_category(interval, day, sessions) if interval else None
        sources = {name: notice_body(name) for name in interval["sources"]} if interval else {}
        if interval:
            verify_notice(sources, interval, market, stock)
        category, observations = classify(quote, notice)
        gaps[key] = {
            "market": market, "stock_id": stock, "date": day, "category": category,
            "entry_or_exit_key": key in edges, "affected_labels": sorted(refs[key]),
            "monthly": quote, **observations, "notice_interval": interval, "notice_sha256s": {name: pins[name] for name in sources},
            "notice_point_in_time_verified": False, "regular_lot_execution_verified": False,
            "cause_unresolved": interval is None,
            "tpex_daily_crosscheck": daily_observation(tpex_daily(day), stock) if market == "tpex" else None,
        }
    require(gaps.keys() == refs.keys(), "NOTICE_SCOPE_CONSERVATION")
    counts = Counter(row["monthly"]["status"] for row in gaps.values())
    require(counts == {"NO_ROW": 98, "UNPRICED_OR_ZERO_VOLUME": 38, CACHE_STATUS: 1},
            "MONTHLY_OUTCOME_CONSERVATION")
    labels = diagnostic_policy(report, gaps, calendar)
    return {
        "status": "V60_VALIDATION_OFFLINE_REPLAY_COMPLETE", "parent_sha256": twse.PARENT_SHA,
        "interval_review_sha256": REVIEW_SHA, "calendar_sha256": digest(json.dumps(
            calendar, separators=(",", ":")).encode()), "monthly_counts": dict(counts),
        "categories": dict(Counter(row["category"] for row in gaps.values())),
        "edge_categories": dict(Counter(gaps[k]["category"] for k in edges)),
        "tpex_daily_counts": dict(Counter(row["tpex_daily_crosscheck"]["status"]
                                          for row in gaps.values() if row["market"] == "tpex")),
        "gaps": list(gaps.values()), "affected_validation_windows": labels,
        "unaffected_validation_windows_from_parent": {
            group["horizon"]: group["complete_validation_windows"] for group in report["results"]
        },
        "approved_new_rows": 0, "approved_training_rows": 0, "label_rebuild": "BLOCKED",
        "model_release": "BLOCKED", "http_requests": 0, "trade_authorized": False,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("root", "evidence", "calendar-supplement", "output"):
        parser.add_argument("--" + name, type=Path, required=True)
    args = parser.parse_args()
    result = run(args.root.absolute(), args.evidence.absolute(), args.calendar_supplement.absolute())
    with args.output.open("x", encoding="utf-8") as stream:
        json.dump(result, stream, ensure_ascii=False, indent=2, allow_nan=False)
    print(json.dumps({k: v for k, v in result.items() if k not in
                      ("gaps", "affected_validation_windows")}, indent=2))


if __name__ == "__main__":
    main()
