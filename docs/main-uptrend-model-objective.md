# Main-uptrend-first model objective — approved development direction

This document records the user's confirmed final model goal: capture as much of each eligible individual stock's primary upward trend as practicable, maximizing net compounded swing returns subject to independent risk limits. It extends v98-main-trend-capture-contract.md and v95-swing-position-lifecycle-contract.md. It does not certify the full ex-post low-to-high move as tradable.

## Prioritized factor backlog
Preserve the existing 34-factor registry and 5/20-session research outputs. Additional factors are candidates, not automatically approved model inputs. Avoid double-counting correlated indicators.

1. Core trend: confirmed HH/HL, BOS/CHoCH, daily MA20/60/120 levels and slopes, completed-week 10/30-week trend. A pivot becomes available only on its confirmation date; weekly values are not visible until their final session closes.
2. Leadership: stock versus market and sector relative returns over 20/60/120 eligible sessions, cross-sectional ranks, relative-strength slope. Require consistent return basis, exact date alignment, validated benchmark and sector membership; no filling absent reference observations.
3. Trend strength: Wilder ADX/DMI(14), directional strength and change; ADX alone does not indicate bullish direction. Volume structure: VCP-like causal contraction, OBV, up/down-volume and pullback-volume ratios, existing equal-volume breakout evidence. Separate raw volume from turnover; no unsupported share-count denominators.
4. Capital flows: existing lagged foreign/trust/dealer, credit and lending evidence; extend to verified 5/20/60-session flow continuity, ownership changes and day-trading ratio when sources permit.
5. Growth and industry: revenue growth acceleration, EPS growth, gross/operating margin, ROE, cash-flow quality, sector strength; require point-in-time publication and revisions. Existing fundamental candidates are not proof of historical availability.
6. Risk and space: ATR, drawdown from observed holding high, structural stop, MA deviation, theoretical equal-move target and next resistance. Keep independent risk vetoes.

## Decision states
Screen/base -> early entry candidate -> breakout/continuation addition candidate -> hold/normal pullback -> deteriorating trend/reduce candidate -> exit -> fresh re-entry candidate. State transitions require dated evidence; unknown evidence is not a negative or zero. A warning is not proof of a reversal. Use separate entry, add, hold and exit evidence, rather than one universal score. Fixed targets are optional benchmarks, not compulsory exits for runner variants.

## Delivery order
- Finish the pending V98 acceptance without changing its tested code or commit.
- V99 priority: causal position and trailing-stop scenarios, then pure trend factor candidates (completed-week, MA120, ADX/DMI, OBV and contraction); independently gated relative-strength and benchmark/sector adapters. Develop as isolated testable modules if needed.
- V100: matched common-window exit comparisons, 40/60-session and censored variable-duration research, portfolio cash/exposure accounting, capture and giveback diagnostics, chronological evaluation. Do not choose a model on already inspected evaluation years.
- V101: explainable individual-stock report with evidence dates, missing factors, entry/add zones, hold rationale, effective stop, reduce/exit and re-entry conditions.
- Continue verified five-year historical coverage in parallel, preserving authenticated archives, source throttling and capacity gates.

## Acceptance objective
Primary: compounded net portfolio return under predeclared drawdown, concentration, exposure, liquidity and cost constraints. Secondary: matched common-window net capture, MFE/MAE, post-exit continuation, giveback, holding time, turnover and risk-adjusted return. No numeric capture target, risk budget or factor weight is declared optimal without validation. Compare simple baselines before adding model complexity. No data leakage, hindsight pivot labels as inputs, or same-bar stop ratcheting. Report missing/censored paths and unverified historical availability, total-return and execution limitations.

No additional paid services, no production Neon writes, no LINE changes, no automated orders, no formal release until existing gates pass. Preserve the excluded securities and current universe constraints. All newly listed factors and lifecycle modules remain planned unless separately implemented and verified.
