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

## Six remaining entry or exit keys

Run the follow-up after the original replay passes. The supplied evidence directory contains the two new exact-date TPEx no-fixed-price reports and the ten official odd-lot reports with paired receipts. The private archive supplies the existing TPEx dated cache and the TWSE MI_INDEX wrapper. The replay checks each market, security and session against the original frozen keys and reads all artifacts offline.

```powershell
$project = Join-Path $env:USERPROFILE '.codex\.chatgpt-projects\g-p-6afaefd97d208191928231cfd177e550'
$archive = Join-Path $env:USERPROFILE 'TwStockPrivate'
$evidence = Join-Path $project 'v60-evidence'
$edgeEvidence = Join-Path $project 'v60-edge-evidence'
$py = Join-Path $archive 'v3-ml-venv\Scripts\python.exe'
$output = Join-Path $project ("v60-edge-replay-{0}.json" -f (Get-Date -Format 'yyyyMMdd-HHmmss-fff'))
& $py -X utf8 -B -m scripts.v60_validation_edge_replay --root $archive --evidence $evidence --calendar-supplement (Join-Path $evidence 'v51-calendar-supplement-qz56in50') --edge-evidence $edgeEvidence --output $output
if ($LASTEXITCODE -ne 0) { throw 'V60 edge evidence replay failed' }
```

| Market | Security and date | Intraday shares / trades | After-hours shares / trades |
| --- | --- | ---: | ---: |
| TPEx | 3178 / 2025-06-02 | 307 / 9 | 0 / 0 |
| TPEx | 5460 / 2025-07-14 | 433 / 20 | 6 / 4 |
| TPEx | 6432 / 2025-01-03 | 14 / 12 | 0 / 0 |
| TPEx | 8024 / 2025-06-18 | 4 / 4 | 0 / 0 |
| TPEx | 8906 / 2025-07-14 | 0 / 0 | 0 / 0 |
| TWSE | 2115 / 2025-05-22 | 96 / 1 | 0 / 0 |

Four TPEx keys with positive monthly counts reconcile to the combined odd-lot trade counts. For 2115, 96 shares, one trade and NTD 2,803, reconcile across the monthly, dated aggregate and odd-lot sources. The observed benchmark close or fill for a regular lot remains unavailable at all six keys. For 8906, the checked reports explicitly record zero activity and the cause remains unresolved. Approval remains at zero, and dated odd-lot evidence does not authorize a shift in execution date, regular-lot price substitution, or rebuilding a return label.

- [TWSE intraday odd-lot report](https://www.twse.com.tw/zh/trading/historical/twtc7u.html)
- [TWSE after-hours odd-lot report](https://www.twse.com.tw/zh/trading/historical/twt53u.html)
- [TPEx dated no-fixed-price report](https://www.tpex.org.tw/zh-tw/mainboard/trading/info/mi-pricing.html)

### TDCC level 16

The Government Data Standards shareholding-tier appendix explains the level-16 adjustment as a discrepancy between the tier share totals and issued shares when a customer account had insufficient selling balance on the business day immediately preceding the data date. The appendix identifies level 17 as the total. It gives no arithmetic sign rule for the raw CSV field. All 46 positive adjustments in the 2026-11-27 snapshot reconcile by subtraction, and further official sign evidence is required before admission.

- [Government Data Standards and shareholding-tier attachment](https://schema.gov.tw/lists/75)
