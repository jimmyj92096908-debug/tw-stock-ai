# Research checkpoint — 2026-11-30 (Taipei)

Status: STAGE_CLOSED_RESEARCH_ONLY. Production model release remains BLOCKED.

## Frozen code baseline
- Branch: line-private-notification-safety-v1.
- Tested commit: c1c8dacea48595c3dfc6a10949dbb14ed3fd69b3.
- CI: https://github.com/jimmyj92096908-debug/tw-stock-ai/actions/runs/46298040946 — success; previous job summary: Python 44 passed; Node 180 passed, 8 skipped, 0 failed.
- Checkpoint is documentation only; do not merge or deploy automatically.
- Offline research modules: full-rate estimated KGI costs; position decisions and ATR trailing protection; trade ledger, performance, drawdown controls; equal-weight, inverse-volatility, HRP and ERC; fee-aware rebalance; purged walk-forward protocol; next-session execution scenarios; continuous frozen-signal replay; authenticated local archive audit.
- LINE private notification, portfolio/alerts and delivery safeguards remain isolated candidates, not an end-to-end approved live service.

## Owner-reported local validation, not independently re-executed in CI
- AES vault unlock successful. All 28 archive files authenticated; 179154 raw rows, 28 excluded, 179126 valid unique OHLCV, 190 observed dates, 956 issuer codes, 2021-11-23 through 2022-09-01. Zero reported archive errors, invalid identity, invalid OHLCV, unsupported precision, duplicate or conflicting keys.
- Local inventory: 8149 candidate files across 46 groups, zero reported scan errors.
- TWSE sample cache: 282/282 response hashes matched local receipts and parsed sessions after skipping leading-zero instrument codes rather than blocking each session. 289180 valid candidate bars, 1103 codes; 2255 leading-zero and 518 excluded rows. TPEx: 282/282 receipt hashes matched and sessions parsed; 232841 candidate bars, 926 codes. Both sample date ranges 2023-01-03 through 2026-11-09; six dates per month in TPEx sample. Not full daily coverage, not proof of current ordinary-stock membership. Hash match is local integrity, not independent source authentication. TPEx date must be independently anchored.
- All 48 V51 history batch gzip JSON files readable; observed root fields batch, research_only, rows, rows_sha256, selected. Row fields market, stock_id, trade_date, open, high, low, close, volume, turnover, transactions, price_change, source. Schema counter 47 includes differing list lengths; does not prove 47 distinct incompatible schemas. Row hashes and entire row roster not yet verified. Do not sum counts across sources before de-duplication.
- Owner-reported new approved training, execution and total-return rows: zero in these audits. No HTTP requests, Neon writes or LINE sends in last local cache audit.
- Separate research baseline: V94 financial source review previously reported ROE candidate coverage 92.4997%, joint 21-factor 91.6355%, not training approval. Re-open local reports before relying on these values for any next computation.

## Resume order (no new local task required at close)
1. Confirm frozen branch and CI. Use existing V51 batch generation scripts and manifests to establish exact canonical rows_sha256 recipe; do not guess a hash encoding. Verify 48 batch identities, all row hashes, dates and selected roster, market/code identity, exact decimals, source and volume units. Report per-market/year counts; isolate conflicts, never overwrite source files.
2. Reconcile authenticated archives, V51, sampled official cache and existing incremental/closure evidence on (market, stock_id, trade_date); preserve provenance; quarantine differing OHLCV. Use independently verified trading calendars and current eligible ordinary-stock roster, exclude delisted issuers and existing exclusions 1589/1808. Current-survivor restriction introduces survivorship bias; report it.
3. Verify independent TPEx date evidence, corporate actions (including splits, dividends and capital reductions), historical source publication/accounting basis, execution limits and fee/tick vintage. No missing data imputation masquerading as verified rows. Do not repeat V94 cache review without new evidence.
4. Only after gates pass, execute bounded historical walk-forward and next-session simulation with full-rate estimated fees, conservative liquidity/slippage and separate final holdout. Existing frozen-signal replay is not a trained signal generator. No proven out-of-sample performance or real fills.
5. Finish production-safe private LINE adapter and quota/owner/delivery verification, then private app. No live webhook, notification scheduling, migrations, account changes or orders authorized by this checkpoint.

## Safety and limitations
No new paid service, production Neon write, raw archive overwrite, live LINE delivery or main merge in this documentation close. No credentials, raw prices, owner account identifiers or private filesystem contents committed. No background work initiated. Existing local schedules are unchanged and were not rechecked. Continue on explicit next request. Never label research candidate coverage or synthetic CI as formal training, backtest or release approval.
