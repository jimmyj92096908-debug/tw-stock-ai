# 2026-12-03 V84 stage checkpoint / 階段性收尾

## Status and evidence

Owner requested a stage close and rest. Stop new retrieval, training and development at the V84 acceptance boundary. This documentation-only branch preserves the accepted code commit; do not substitute the checkpoint documentation commit for the accepted executable SHA. No production deployment, merge, scheduling change, LINE operation, Neon write, or trade is authorized by this checkpoint.

- Accepted executable branch: `v84-twse-credit-sbl-history-pilot`.
- Accepted executable commit: `e2de0adb55ef35d6149a8a1a93f34b1edc280499`.
- Owner's Windows console report: V84 LOCAL ACCEPTANCE COMPLETE; 354 tests passed (V60–V84 plus 10 V51 regression tests; not total repository test coverage).
- Status: `V84_TWSE_CREDIT_SBL_HISTORY_PILOT_COMPLETE`.
- Evidence is the owner-provided local acceptance transcript; remote assistant has not accessed the private archives or independently authenticated the local clock.
- Private archive directory: `%USERPROFILE%\TwStockPrivate`. Keep all private archives and keys local.
- V84 encrypted archive: `v84-twse-history-pilot-20261203-050316-403.v51seed`, 2,403,035 bytes, SHA-256 `e7018cfa86230bef339afc9cacea3d073a807a82bb8684b3092cf0b43e6012d6`.
- V84 raw source folder: same archive stem plus `-sources`; includes ten source files, ten receipts and report.json.
- V83 archive: `v83-credit-reconciliation-20261203-045927-449.v51seed`, SHA-256 `2ec1102096aedfe4ad1b579882af3487fd94d903b27eb3e617973c3fce952298`.
- V79 repaired report: `v79-repaired-acceptance-20261203-043435-726.json`.
- V74 frozen model archive: `v74-frozen-models-20261202-162121-553.v51seed`, SHA-256 `116f82f919912bbb5503988c2accf23eae7fe4fd0f4302045dc4b5e08237c235`.

## V84 results

Five reference sessions: 2026-11-23 through 2026-11-27 inclusive. Ten official HTTP requests, all parsed, five complete source pairs, no first failure. Dec 2 baseline replay: 897 credit records and 864 SBL candidate records, factor-value parity true.

Frozen Dec 1 research roster: TWSE 901, TPEx 528; historical target-date roster not verified. The five-day TWSE pilot has 4,505 stock-day slots per source. Credit reviewed 4,485, candidates 4,370; lending-sale reviewed 4,490, candidates 4,317. These counts are source-specific and cannot be added as distinct stock-days. Credit daily arithmetic matches 8,970/8,970. Source-missing stock-days: credit 20; lending-sale 15.

| Adjacent reference sessions | Margin differences | Short differences | SBL differences |
|---|---:|---:|---:|
| Nov 23–24 | 34 | 1 | 0 |
| Nov 24–25 | 2 | 0 | 0 |
| Nov 25–26 | 0 | 0 | 0 |
| Nov 26–27 | 1 | 0 | 0 |
| Total | 37 | 1 | 0 |

Continuity totals: margin 3,551 match / 37 different / 16 missing; short 3,587 match / 1 different / 16 missing; SBL 3,592 match / 0 different / 12 missing. The 38 differences are balance-field/session transitions, not necessarily 38 distinct stocks. Preserve all endpoints. Do not assume company actions or corrections without evidence. Same-date cross-source checks: 2,914 nonzero exact 1000x relationships, 1,571 both zero and five missing endpoints; no other differences recorded. Unit certification remains blocked.

## Current research capability

- 1,005,064 historical research feature rows, 810 signal dates, 15 factors (12 technical, three institutional).
- 34-factor candidate architecture: 12 technical, three institutional, four fundamental, three valuation, three TDCC ownership, five credit, four SBL. Nineteen additional factors not yet jointly trained.
- Six frozen research models: logistic15, linear15, quadratic135 for 5 and 20 sessions.
- V78 individual factor diagnostics and V79 leave-one-factor-out Ridge diagnostics completed. Do not select parameters or factor direction using previously examined 2025/2026 periods as if unseen.
- V75 ensemble, V76 protective path, V77 allocation stress research completed. Stress paths are not actual daily NAV or realized performance.
- V83 daily credit candidate coverage: 1,381/1,429; margin change 1,381; short change 895. V82 SBL candidate coverage 1,366/1,429. These are Dec 2 snapshot coverages only.
- No validated profitable released strategy. V71 2025 20-session quadratic >=1% predicted net group: known n=223, win 64.13%, mean +1.829%, PF 1.800; 2026 same group win 47.06%, PF 1.164. Historical raw-price research, not prospective proof. V72 concentration and cost stress further limit conclusions.
- V84 approved training rows=0, approved total-return rows=0, model_fit_runs=0, actual_predictions_issued=0; model_release=BLOCKED, trade_authorized=false. No production Neon writes or LINE sends in V84.

## Resume plan (not executed)

1. Start from the accepted V84 executable SHA; authenticate the V84 archive and raw receipts locally. Recompute per-stock transitions for 38 differing credit fields. Diagnose possible corporate action, revision, eligibility, or source definition evidence; don't invent causes. Preserve 44 missing field endpoints across credit and SBL. Do not overwrite raw evidence.
2. Verify date-specific TPEx historical endpoints and bounded pilot (current snapshot endpoint is not historical evidence). Keep per-market dated receipts.
3. Implement checkpointed, rate-limited, resumable historical credit/SBL capture with explicit stop conditions, source-date validation, immutable receipts, no duplicate data, bounded storage and coverage by date/market. Pilot across older date ranges before bulk expansion.
4. Build time-consistent candidate panel and strengthen fundamental/TDCC historical vintages, industry, liquidity and other remaining factor families. No backdated first-observed timestamps. Maintain point-in-time roster limitations and current exclusions.
5. Train expanded models only in a clearly designated research scope with purged chronological splits, same-cohort baselines and costs. Full release requires verified total-return and fill paths, source timing, true prospective frozen predictions and settlement, robust profitability/risk and independent acceptance.

## Owner constraints / safe stop

Zero additional paid services; exclude delisted securities and 1589, maintain existing 1808 exclusion; disclose survivorship bias. No production Neon writes without separately bounded authorization; no LINE modifications or additional messages; no trade authorization. Do not remove release gates. Keep Windows scheduled tasks unchanged; checkpoint does not certify whether existing tasks are running or scheduled, and does not stop them. No new task was started for this closeout. User may rest without executing another development command. Resume with "從 V84 階段性收尾繼續".
