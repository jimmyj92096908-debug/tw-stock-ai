# Main-trend capture — swing research acceptance extension

Extends docs/v95-swing-position-lifecycle-contract.md with the user's explicit preference to capture as much of an individual stock's primary upward swing as reasonably achievable. This is an optimization objective, not a claim that the full ex-post low-to-high move is tradable.

## Causal regime and lifecycle
- Use closed daily bars and completed weekly bars. Investigate early entry after confirmed base/support recovery, fresh breakout, and confirmed higher-low continuation as separately frozen entry alternatives.
- Distinguish normal retracement, deteriorating trend, and confirmed invalidation. Compare structure, ATR, MA20/60 and volume/chip diagnostics; missing evidence must remain unknown. An isolated warning is not proof of reversal.
- Compare fixed-target benchmark with a no-fixed-target runner, partial target realization plus runner, and causal monotone trailing exits. An equal-move projection is informational, not an automatic exit for runner variants.
- No forced 5/20/40/60-session liquidation in dynamic variants; horizon-limited variants are explicit benchmarks. Use a declared common administrative observation endpoint and report open/censored positions separately.
- Preserve protective initial risk and never lower a previously active protective stop. Any regime-dependent trail change must obey prior-session information and monotonicity; risk controls override capture objectives.
- After a completed exit, permit a separately evaluated re-entry only from a fresh confirmed event with newly assessed risk, available cash, costs and exposure limits. Do not retroactively undo a prior stop or merge re-entry into an uninterrupted trade. No averaging down by default.

## Capture metrics and paired evaluation
- Freeze the same entry, eligible stock/date cohort, price basis, common observation window, availability and fill assumptions for comparing exit rules. Holdout years already inspected are retrospective research, never a fresh validation set.
- Report trade-level net return and holding days, MFE/MAE, exit giveback, censored/missing paths and portfolio-level net compounded return, drawdown, turnover and risk-adjusted metrics.
- For a matched entry and fixed common evaluation window, the ex-post maximum favorable excursion (MFE) is max(0, maximum observed comparable high / entry price - 1). Compute net return / this common MFE only when MFE > 0 and both quantities are known on the same consistent price basis. Negative ratios are allowed for losing trades; report distribution and denominators, do not clip or equate this diagnostic with win probability. A common-window high may occur after the strategy exits. A trade's own holding-window MFE is a separate diagnostic and must not substitute for the common-window denominator.
- To avoid a moving denominator or hindsight segmentation advantage, compare capture ratios only on common observation windows and matched known paths. For staged entries/partial exits/re-entry, use an explicitly defined exposure/cash-flow benchmark and net portfolio results, not a simple single-entry price ratio.
- Report post-exit continuation and premature-exit diagnostics at predeclared follow-up horizons, e.g. 5/20 sessions; if follow-up is missing, mark unknown. These are outcome diagnostics only, never available to the earlier decision.
- Ex-post swing-low/high boundaries may be used for separately described descriptive benchmarks only. Do not tune thresholds on these outcomes in evaluation periods. Do not promise capture of the entire swing or select parameters merely by the highest retrospective capture.
- Primary selection objective remains compounded net return subject to independently frozen risk and exposure constraints. Capture and giveback are secondary diagnostics; evaluate sufficient independent windows, stability, cost and execution stress, and untouched forward evidence.

## Delivery and gates
V99: implement causal stop/position-state scenarios and synthetic no-lookahead, gap, missing-session, no-forced-target and re-entry tests. V100: implement matched common-window capture diagnostics and portfolio comparison before any optimization. V101: report trend state, initial/add/exit rationale, effective stop date, runner/re-entry conditions and limitations. These are planned requirements, not completed features. No formal model release, automated orders, additional paid services, LINE changes or production Neon writes. Preserve current excluded universe and V98 pending acceptance.
