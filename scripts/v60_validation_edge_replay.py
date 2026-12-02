"""Reconcile the six frozen unresolved validation edges with dated exchange archives."""
import argparse
import base64
from collections import Counter
from datetime import datetime
from functools import cache
import json
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from scripts.v51_tpex_daily_quotes_bridge import select_table
from scripts.v60_validation_offline_replay import (
    _is_reparse, daily_evidence, daily_observation, digest, pinned, read,
    require, roc, run as replay_validation,
)
from src.official_market_feed import nonnegative_int, numeric
from src.tpex_dated_bulk_canary import clean_field


EDGES = {
    ("tpex", "3178", "2025-06-02"),
    ("tpex", "5460", "2025-07-14"),
    ("tpex", "6432", "2025-01-03"),
    ("tpex", "8024", "2025-06-18"),
    ("tpex", "8906", "2025-07-14"),
    ("twse", "2115", "2025-05-22"),
}
SUPPLEMENT_DAYS = {"2025-06-18", "2025-07-14"}
TPEX_BASE = "https://www.tpex.org.tw/www/zh-tw/afterTrading/"
TWSE_BASE = "https://www.twse.com.tw/rwd/zh/afterTrading/"
TWSE_DAY_PIN = "8ef0ea7265cffa286c7406e8c23f7478c32df0782b17216e972d884b145148ad"
BODY_PINS = {
    "tpex-aggregate-2025-07-14": "fe94e0e04b3bb9554022ff92f16e20039815366aed3146fd07a1202cf8f1abae",
    "tpex-daily-2025-06-18": "dbc8d15185fd1a1868fa00c0d6adc97c5655b5119e3eca478024e04c65242ca3",
    "tpex-daily-2025-07-14": "9e77ed8db0dce9cc061c38fd41091cc3ebee7d718c6a8edc76a85b91fe9bdcd2",
    "tpex-after-hours-2025-01-03": "c8715c008a3db4694ab367a45ebcbef1b420a82103bca83e15f665ec9c089811",
    "tpex-after-hours-2025-06-02": "6ba4c629b67b8fa767c842efc02f96060a15f2eb1193f7e9a0cc1748653de0c8",
    "tpex-after-hours-2025-06-18": "b7e4dfb3ff0f06e5df7700dfc28ae95fc609328031f1e86921526623ed6c6fef",
    "tpex-after-hours-2025-07-14": "3d2a9511b340e80bdfc57e5b85fa02ce869994611e2ccdf7e02ed421f2cc61fa",
    "tpex-intraday-2025-01-03": "95c62f4e1a2be5eff3d680953b55d1874e201e68386de2963802c1b84f3af905",
    "tpex-intraday-2025-06-02": "106a1f09f074ebc5c99b0ce58076b7d902b6050bdf10ebcf544674629b74e3d1",
    "tpex-intraday-2025-06-18": "92b48ac3ead311c74fccaf1300bfa1fcebc5b430f0ec58a6624c6ad5fa7d08fb",
    "tpex-intraday-2025-07-14": "26a91d827884cb49447d3e24c79fdb21b5bdf6e9d86931a7460c1e106b986ca1",
    "twse-after-hours-2025-05-22": "d8d3d9224d22992399dae1a8dd6a3444de61681ff77ea19febb1efb42dfc250f",
    "twse-intraday-2025-05-22": "ecf7389e93e46f19630c9b10c5136967adc4a072f2f9e606291000ebfda4d42c",
}


def indexed_rows(fields, rows, key_field, names):
    fields = tuple(map(clean_field, fields))
    required = (key_field, *names)
    require(len(set(fields)) == len(fields) and set(required) <= set(fields), "EDGE_TABLE_FIELDS")
    require(isinstance(rows, list) and rows and all(
        isinstance(row, list) and len(row) == len(fields) for row in rows
    ), "EDGE_TABLE_ROWS")
    key, *indexes = (fields.index(name) for name in required)
    result = {row[key].strip(): [row[i] for i in indexes] for row in rows}
    require(len(result) == len(rows), "EDGE_DUPLICATE_SECURITY")
    return result


def proof(receipt, receipt_raw, raw):
    stamp = datetime.fromisoformat(receipt["captured_at_utc"])
    require(stamp.utcoffset() is not None and receipt["size"] == len(raw), "EDGE_RECEIPT_METADATA")
    return {
        "source": receipt["source"], "params": receipt["params"], "date": receipt["date"],
        "body_sha256": digest(raw), "receipt_sha256": digest(receipt_raw),
        "captured_at_utc": receipt["captured_at_utc"],
    }


def odd_lot_table(raw, day, session):
    doc = json.loads(raw)
    table, = doc["tables"]
    date_digits = day.replace("-", "")
    intraday = session == "intraday"
    title = "盤中零股每日收盤行情" if intraday else "盤後零股每日收盤行情"
    require(doc["stat"] == "ok" and doc["date"] == date_digits and table["title"] == title
            and table["date"] == (date_digits if intraday else roc(day))
            and (intraday or doc.get("template") == "/template/afterTrading/odd")
            and table["totalCount"] == len(table["data"]), "TPEX_ODD_TABLE_IDENTITY")
    price = "最後成交價" if intraday else "成交價格(元)"
    amount = "成交金額(元)" if intraday else "成交金額"
    return indexed_rows(table["fields"], table["data"], "代號",
                        ("成交股數", "成交筆數", amount, price))


def dated_archive(folder, stem, day, source, params):
    raw = pinned(folder, stem + ".response.json", BODY_PINS[stem])
    receipt_raw = read(folder, folder / (stem + ".receipt.json"), 16384)
    receipt = json.loads(receipt_raw)
    require(receipt["source"] == source and receipt["date"] == day and receipt["params"] == params
            and receipt["raw_sha256"] == digest(raw), "EDGE_RECEIPT_IDENTITY")
    return raw, proof(receipt, receipt_raw, raw)


def tpex_odd_lot(folder, day, session):
    intraday = session == "intraday"
    params = {"date": day.replace("-", "/"), "response": "json"}
    if not intraday:
        params["type"] = "Daily"
    source = TPEX_BASE + ("oddQuote" if intraday else "odd")
    raw, provenance = dated_archive(folder, f"tpex-{session}-{day}", day, source, params)
    return odd_lot_table(raw, day, session), provenance


def twse_odd_lot(folder, day, session):
    intraday = session == "intraday"
    source = TWSE_BASE + ("TWTC7U" if intraday else "TWT53U")
    params = {"date": day.replace("-", ""), "selectType": "ALLBUT0999", "response": "json"}
    raw, provenance = dated_archive(folder, f"twse-{session}-{day}", day, source, params)
    body = json.loads(raw)
    title = roc_title_date(day) + (" 盤中零股交易行情單" if intraday else " 盤後零股交易行情單")
    require(body["stat"] == "OK" and body["date"] == params["date"] and body["title"] == title
            and body["type"] == params["selectType"] and body["hints"] == "單位：元、股"
            and body["total"] == len(body["data"]), "TWSE_ODD_TABLE_IDENTITY")
    price = "當日最後一次成交價" if intraday else "成交價"
    return indexed_rows(body["fields"], body["data"], "證券代號",
                        ("成交股數", "成交筆數", "成交金額", price)), provenance


def tpex_aggregate_8906(folder):
    day = "2025-07-14"
    params = {"date": "2025/07/14", "response": "json"}
    raw, provenance = dated_archive(folder, "tpex-aggregate-2025-07-14",
                                    day, TPEX_BASE + "dailyQuotes", params)
    table = select_table(raw, day, allowed_dates={day})
    require(table["totalCount"] == len(table["data"]), "TPEX_AGGREGATE_ROW_COUNT")
    names = ("開盤", "最高", "最低", "收盤", "成交股數", "成交筆數", "成交金額(元)",
             "最後買價", "最後買量(張數)", "最後賣價", "最後賣量(張數)")
    row = indexed_rows(table["fields"], table["data"], "代號", names)["8906"]
    ohlc = [value.strip() for value in row[:4]]
    shares, count, amount = map(nonnegative_int, row[4:7])
    bid, ask = map(numeric, (row[7], row[9]))
    bid_lots, ask_lots = map(nonnegative_int, (row[8], row[10]))
    require(ohlc == ["---"]*4 and shares == count == amount == 0
            and all(v is not None and v > 0 for v in (bid, bid_lots, ask, ask_lots)),
            "TPEX_AGGREGATE_EXACT_QUOTED_ZERO")
    return {
        **provenance, "status": "QUOTED_WITH_ZERO_REPORTED_EXECUTIONS",
        "raw_ohlc": ohlc, "reported_shares": shares, "reported_trade_count": count,
        "reported_turnover_ntd": amount, "last_displayed_bid": str(bid), "last_displayed_ask": str(ask),
        "last_displayed_bid_lots": bid_lots, "last_displayed_ask_lots": ask_lots,
    }


def trade_observation(archive, stock):
    rows, provenance = archive
    if stock not in rows:
        return {**provenance, "status": "NO_SECURITY_ROW"}
    shares, count, amount, price = rows[stock]
    shares, count, amount = map(nonnegative_int, (shares, count, amount))
    price = numeric(price)
    if shares == amount == count == 0 and price in (None, 0):
        status = "ZERO_REPORTED_TOTALS"
    elif all(value is not None and value > 0 for value in (shares, count, amount, price)):
        status = "POSITIVE_ODD_LOT_TRADE"
    else:
        status = "ODD_LOT_ROW_REVIEW_REQUIRED"
    return {**provenance, "status": status, "reported_shares": shares, "reported_trade_count": count,
            "reported_turnover_ntd": amount, "reported_last_trade_price": str(price) if price is not None else None}


def roc_title_date(day):
    return roc(day).replace("/", "年", 1).replace("/", "月") + "日"


def twse_daily(root, day, stock):
    folder = root / "v5-adv20-official-cache"
    wrapper = pinned(folder, f"twse-{day}.json", TWSE_DAY_PIN)
    doc = json.loads(wrapper)
    raw = base64.b64decode(doc["raw_base64"], validate=True)
    url = urlsplit(doc["url"])
    params = {"response": "json", "date": day.replace("-", ""), "type": "ALLBUT0999"}
    require(doc["market"] == "twse" and doc["date"] == day and doc["sha256"] == digest(raw)
            and url._replace(query="").geturl() == TWSE_BASE + "MI_INDEX"
            and parse_qs(url.query) == {k: [v] for k, v in params.items()}, "TWSE_DAILY_RECEIPT_IDENTITY")
    body = json.loads(raw)
    require(body["stat"] == "OK" and body["date"] == params["date"]
            and all(body["params"].get(k) == v for k, v in params.items()), "TWSE_DAILY_RESPONSE_IDENTITY")
    title = roc_title_date(day)
    table, = (table for table in body["tables"] if table.get("title", "").startswith(
        title + " 每日收盤行情(全部("))
    rows = indexed_rows(table["fields"], table["data"], "證券代號", (
        "開盤價", "最高價", "最低價", "收盤價", "成交股數", "成交筆數", "成交金額",
    ))
    opening, high, low, close, shares, trades, amount = rows[stock]
    ohlc = [opening, high, low, close]
    require(all(str(value).strip() == "--" for value in ohlc), "TWSE_EDGE_DAILY_PRICE_REVIEW")
    return {
        "source": TWSE_BASE + "MI_INDEX", "date": day, "body_sha256": digest(raw),
        "receipt_sha256": digest(wrapper), "status": "DAILY_UNPRICED_EXACT_ROW", "raw_ohlc": ohlc,
        "reported_shares": nonnegative_int(shares), "reported_trade_count": nonnegative_int(trades),
        "reported_turnover_ntd": nonnegative_int(amount),
    }


TRADE_TOTALS = ("reported_shares", "reported_trade_count", "reported_turnover_ntd")


def twse_monthly(root, day, stock, quote):
    folder = root / "v60-validation-twse-monthly-pilot-02"
    raw = pinned(folder, f"twse-{stock}-{day[:7]}.response.json", quote["body_sha256"])
    doc = json.loads(raw)
    rows = indexed_rows(doc["fields"], doc["data"], "日期", ("成交股數", "成交筆數", "成交金額"))
    return dict(zip(TRADE_TOTALS, map(nonnegative_int, rows[roc(day)]), strict=True))


def reconcile_trade_counts(aggregate, sessions):
    if aggregate is None or any(row["status"] not in {
        "ZERO_REPORTED_TOTALS", "POSITIVE_ODD_LOT_TRADE",
    } for row in sessions):
        return "NOT_COMPARABLE"
    return ("ODD_LOT_REPORTED_COUNTS_MATCH_AGGREGATE" if
            sum(row["reported_trade_count"] for row in sessions) == aggregate
            else "AGGREGATE_COUNTS_NOT_EXPLAINED_BY_CHECKED_ODD_LOTS")


def twse_totals_match(monthly, daily, sessions):
    return all(monthly[key] is not None and all(row.get(key) is not None for row in sessions)
               and monthly[key] == daily[key] == sum(row[key] for row in sessions)
               for key in TRADE_TOTALS)


def edge_status(daily, sessions):
    if daily["status"] not in {"DAILY_ZERO_TOTALS_NO_OHLC", "DAILY_UNPRICED_EXACT_ROW"}:
        return "DAILY_SOURCE_REQUIRES_REVIEW"
    if any(row["status"] == "POSITIVE_ODD_LOT_TRADE" for row in sessions):
        return "ODD_LOT_TRADES_CONFIRMED_REGULAR_LOT_BAR_UNAVAILABLE"
    if all(row["status"] == "ZERO_REPORTED_TOTALS" for row in sessions) and daily["reported_shares"] == 0:
        return "ZERO_TOTALS_IN_CHECKED_SESSIONS_CAUSE_UNRESOLVED"
    return "CHECKED_SOURCES_DO_NOT_ESTABLISH_TRADES_OR_HALT"


def run(root, evidence, calendar, edge_evidence):
    baseline = replay_validation(root, evidence, calendar)
    require(all(path.is_dir() and not _is_reparse(path)
                for path in (edge_evidence, *edge_evidence.parents)), "EDGE_ARCHIVE_UNAVAILABLE")
    rows = [row for row in baseline["gaps"] if row["entry_or_exit_key"] and row["cause_unresolved"]]
    require(len(rows) == len(EDGES) and {(r["market"], r["stock_id"], r["date"]) for r in rows} == EDGES,
            "FROZEN_EDGE_SCOPE")

    @cache
    def tpex_daily(day):
        cached = daily_evidence(root / "official-tpex-bulk-price-cache", day)
        if cached is not None or day not in SUPPLEMENT_DAYS:
            return cached
        source = daily_evidence(edge_evidence / "daily", day)
        require(source is not None and source[1]["body_sha256"] == BODY_PINS[f"tpex-daily-{day}"],
                "TPEx_EDGE_DAILY_PIN")
        return source

    @cache
    def odd_lot(market, day, session):
        folder = edge_evidence / "odd-lot"
        return (tpex_odd_lot(folder, day, session) if market == "tpex"
                else twse_odd_lot(folder, day, session))

    checks = []
    for row in rows:
        market, stock, day = row["market"], row["stock_id"], row["date"]
        daily = (daily_observation(tpex_daily(day), stock) if market == "tpex"
                 else twse_daily(root, day, stock))
        intraday, after_hours = (trade_observation(odd_lot(market, day, session), stock)
                                 for session in ("intraday", "after-hours"))
        sessions = intraday, after_hours
        monthly = twse_monthly(root, day, stock, row["monthly"]) if market == "twse" else None
        aggregate = monthly["reported_trade_count"] if monthly is not None else row["reported_trade_count"]
        checks.append({
            "market": market, "stock_id": stock, "date": day, "affected_labels": row["affected_labels"],
            "monthly_quote": row["monthly"], "aggregate_reported_trade_count": aggregate,
            "daily": daily, "intraday_odd_lot": intraday, "after_hours_odd_lot": after_hours,
            "status": edge_status(daily, sessions),
            "trade_count_alignment": reconcile_trade_counts(aggregate, sessions),
            "twse_monthly_totals": monthly,
            "twse_aggregate_totals_match": twse_totals_match(monthly, daily, sessions) if monthly else None,
            "aggregate_exchange_quote": tpex_aggregate_8906(edge_evidence / "case8906")
            if (market, stock, day) == ("tpex", "8906", "2025-07-14") else None,
            "regular_lot_execution_verified": False, "formal_halt_established": False,
            "return_label": None,
        })
    return {
        "status": "V60_EDGE_EVIDENCE_REPLAY_COMPLETE",
        "parent_sha256": baseline["parent_sha256"], "calendar_sha256": baseline["calendar_sha256"],
        "edge_count": len(checks), "edge_status_counts": dict(Counter(row["status"] for row in checks)),
        "edge_checks": checks, "approved_new_rows": 0, "approved_training_rows": 0,
        "label_rebuild": baseline["label_rebuild"], "model_release": baseline["model_release"],
        "http_requests": 0, "trade_authorized": False,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("root", "evidence", "calendar-supplement", "edge-evidence", "output"):
        parser.add_argument("--" + name, type=Path, required=True)
    args = parser.parse_args()
    result = run(*(path.absolute() for path in (
        args.root, args.evidence, args.calendar_supplement, args.edge_evidence,
    )))
    with args.output.open("x", encoding="utf-8") as stream:
        json.dump(result, stream, ensure_ascii=False, indent=2, allow_nan=False)
    print(json.dumps({k: v for k, v in result.items() if k != "edge_checks"}, indent=2))


if __name__ == "__main__":
    main()
