"""Isolated 3416 issuer cash evidence capture. Research only, no label approval."""
import argparse
import datetime as dt
import hashlib
from html.parser import HTMLParser
import json
from pathlib import Path
import urllib.request

URL = "https://www.winmate.com/zh-TW/Corporate/ShareholdersDividend"
HEADER = ("年度", "現金股利", "股票股利", "合計", "股東會日期", "除權息交易日", "現金股利發放日")
EXPECTED = ("111", "5", "0", "5", "2023/5/30", "2023/6/30", "2023/7/21")
LIMIT = 4 * 1024 * 1024

class Tables(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.tables = []
        self.table = self.row = self.cell = None
        self.depth = 0

    def finish_cell(self):
        if self.cell is not None:
            self.row.append(" ".join("".join(self.cell).split()))
            self.cell = None

    def finish_row(self):
        if self.row is not None:
            self.finish_cell()
            self.table.append(tuple(self.row))
            self.row = None

    def handle_starttag(self, tag, attrs):
        if tag == "table":
            self.depth += 1
            if self.depth == 1:
                self.table = []
            else:
                raise ValueError("nested table: manual review required")
        elif self.depth == 1 and tag == "tr":
            self.finish_row()
            self.row = []
        elif self.depth == 1 and tag in ("td", "th") and self.row is not None:
            # HTML permits td/th end tags to be omitted before another cell.
            self.finish_cell()
            self.cell = []
        elif self.depth == 1 and tag in ("thead", "tbody", "tfoot"):
            self.finish_row()
        elif self.cell is not None and tag == "br":
            self.cell.append(" ")

    def handle_data(self, data):
        if self.cell is not None:
            self.cell.append(data)

    def handle_endtag(self, tag):
        if self.depth == 1 and tag in ("td", "th") and self.cell is not None:
            self.finish_cell()
        elif self.depth == 1 and tag in ("tr", "thead", "tbody", "tfoot"):
            self.finish_row()
        elif tag == "table" and self.depth == 1:
            self.finish_row()
            self.tables.append(self.table)
            self.table = None
            self.depth = 0

def inspect(raw):
    if not raw or len(raw) > LIMIT:
        raise ValueError("invalid body length")
    html = raw.decode("utf-8-sig", errors="strict")
    parser = Tables()
    parser.feed(html)
    parser.close()
    if parser.depth:
        raise ValueError("unclosed table")
    tables = [t for t in parser.tables if HEADER in t]
    if len(tables) != 1:
        raise ValueError("dividend table missing or ambiguous")
    t = tables[0]
    if t.count(HEADER) != 1:
        raise ValueError("duplicate header")
    rows = [r for r in t[t.index(HEADER)+1:] if r and r[0] == "111"]
    if rows != [EXPECTED]:
        raise ValueError("2022 issuer dividend row absent, changed or duplicated")
    return {
        "status": "ISSUER_3416_CASH_CANDIDATE_ONLY",
        "market": "twse", "stock_id": "3416", "ex_date": "2023-06-30",
        "cash_ntd_per_share": "5", "stock_dividend_ntd": "0",
        "payment_date": "2023-07-21", "source_url": URL,
        "raw_sha256": hashlib.sha256(raw).hexdigest(),
        "historical_publication_time_verified": False,
        "cash_entitlement_verified": False,
        "corporate_action_coverage_verified": False,
        "new_cash_witnesses": 0, "approved_total_return_rows": 0,
        "approved_training_rows": 0, "model_fit_runs": 0,
        "production_neon_writes": 0, "line_messages_sent": 0,
        "model_release": "BLOCKED"
    }

class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        raise ValueError("unexpected redirect")

def capture(out):
    if out.exists():
        raise FileExistsError("output already exists")
    opener = urllib.request.build_opener(NoRedirect())
    req = urllib.request.Request(URL, headers={"User-Agent": "Mozilla/5.0", "Accept": "text/html", "Accept-Encoding": "identity"})
    with opener.open(req, timeout=20) as response:
        if response.status != 200 or response.geturl() != URL or response.headers.get_content_type() != "text/html":
            raise ValueError("unexpected response")
        raw = response.read(LIMIT + 1)
    if not raw or len(raw) > LIMIT:
        raise ValueError("invalid body length")
    out.mkdir(parents=False, exist_ok=False)
    with (out / "source.html").open("xb") as f:
        f.write(raw)
    report = inspect(raw)
    report["observed_at_utc"] = dt.datetime.now(dt.timezone.utc).isoformat()
    report["http_requests"] = 1
    with (out / "candidate.json").open("x", encoding="utf-8") as f:
        json.dump(report, f, indent=2, ensure_ascii=False, allow_nan=False)
    return report

def replay(source):
    # Prior failed capture saved raw bytes but not a retrieval receipt.
    # Do not invent the original observation time or promote source provenance.
    with source.open("rb") as f:
        raw = f.read(LIMIT + 1)
    report = inspect(raw)
    report.update({"http_requests": 0, "replayed_from_saved_bytes": True,
                   "original_retrieval_receipt_verified": False,
                   "observed_at_utc": None,
                   "replayed_at_utc": dt.datetime.now(dt.timezone.utc).isoformat()})
    return report

if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    group = p.add_mutually_exclusive_group(required=True)
    group.add_argument("--output", type=Path)
    group.add_argument("--replay", type=Path)
    a = p.parse_args()
    report = replay(a.replay) if a.replay is not None else capture(a.output)
    print(json.dumps(report, indent=2, ensure_ascii=True, allow_nan=False))
