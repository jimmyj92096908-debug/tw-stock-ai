# V60 offline validation evidence replay

Run from the repository in Windows PowerShell with Python 3.11 and the project's dependencies installed. The archive paths are explicit. The private root supplies both TWSE monthly pilot directories and the existing official STOCK_DAY cache. It also supplies any paired TPEx dated artifacts in official-tpex-bulk-price-cache. The evidence directory supplies the frozen audit, the three preserved TPEx resume directories, the frozen calendar and supplement, the notice bodies and the pinned v3 review index.

```powershell
$archive = Join-Path $env:USERPROFILE 'TwStockPrivate'
$evidence = (Resolve-Path '..\v60-evidence').Path
$output = Join-Path (Get-Location) ("v60-replay-{0}.json" -f (Get-Date -Format 'yyyyMMdd-HHmmss-fff'))
python -B -m unittest discover -s tests -p 'test_v60*.py' -v
if ($LASTEXITCODE -ne 0) { throw 'V60 tests failed' }
python -B -m scripts.v60_validation_offline_replay --root $archive --evidence $evidence --calendar-supplement (Join-Path $evidence 'v51-calendar-supplement-qz56in50') --output $output
if ($LASTEXITCODE -ne 0) { throw 'V60 replay failed' }
```

The replay uses archived reports as hash commitments, checks receipts and raw responses, reproduces each issuer-month result and joins the original validation calendar by market, issuer and session. The cache-only TWSE observation is replayed against receipt-matched payload bytes. These hashes verify local archive consistency. Receipt matching alone cannot authenticate provenance.

| Retrospective finding | All keys | Entry or exit keys |
| --- | ---: | ---: |
| Corporate action stop | 80 | 19 |
| Full-day news halt | 18 | 7 |
| Regulatory stop | 18 | 2 |
| No valid regular-lot bar and cause unresolved | 21 | 6 |
| Total | 137 | 34 |

The monthly evidence independently reports 98 absent rows and 39 rows without a valid bar. Both observations are retained even when a halt overlaps. TPEx trade count, reported volume unit and raw OHLC stay separate. Eight TPEx rows with zero reported lots have positive trade counts. Positive reported lots also coexist with missing OHLC for 2729 on 2025-07-03 and 5287 on 2025-07-07. The separate dated TPEx no-fixed-price archive covers 14 of the 44 TPEx keys. Eight exact security rows show zero shares, zero trades and missing OHLC, including 2729 and 5287 on the dates above. Six keys have no row in the dated table. Another 30 keys have no dated archive in the local cache. Dated intraday and after-hours odd-lot records remain pending. Aggregate quantities cannot establish a regular-lot open or close execution.

- [TPEx official daily quote](https://www.tpex.org.tw/web/stock/aftertrading/daily_close_quotes/stk_quote_result.php?l=zh-tw&o=htm)
- [TPEx official intraday odd-lot close](https://www.tpex.org.tw/zh-tw/mainboard/trading/info/odd-lot/pricing.html)
- [TPEx official after-hours odd-lot close](https://www.tpex.org.tw/zh-tw/mainboard/trading/info/odd-lot/post-pricing/day.html)

The retrospective halt classification is kept outside score-time features. The 43 affected five-day and 52 affected twenty-day security windows retain the original calendar endpoints and null returns. Missing entry and exit bars block execution on their respective dates. Internal gaps also keep the window out of training. The input audit supplies aggregate counts for its complete validation dates. This replay does not materialize a full sample label dataset. The archived tables and TPEx notices support date anchors, while contemporaneous exchange publication timestamps, complete original notice archives and independent regular-lot execution evidence remain acceptance gates.

The existing TDCC arithmetic audit reports 46 signed adjustment rows, 32 TWSE and 14 TPEx. All 46 reconcile when subtracting the signed adjustment. TDCC's public notes confirm ID aggregation and that the total includes unclaimed odd lots or securities payment certificates. The official sign convention and the meaning of the adjustment for this snapshot still require primary-source confirmation. No extra TDCC rows are admitted.

- [TDCC official report notes](https://original-www.tdcc.com.tw/portal/zh/smWeb/qryStock)
