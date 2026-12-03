# Four-dimension swing strategy — research contract

This extends the existing 34-factor architecture; it does not replace the V94 matched-model research or authorize a release.

| Stage | Scope |
|---|---|
| V95 | Confirmed swing pivots, breakout threshold, equal-price and equal-ratio projections |
| V96 | Prior impulse volume, relative volume, follow-through and high-volume bearish candle diagnostics |
| V97 | MA5/20/60, slopes, deviation, gaps, neckline and support/resistance zones |
| V98 | Institutional flows, margin, lending, day-trading and ownership structure; independent provenance gates |
| V99 | Four-dimension score and chronological research backtest |
| V100 | Matched comparison with existing AI factors, calibration and independent risk controls |
| V101 | Explainable individual-stock report with evidence, invalidation and missing-data flags |

## V95 frozen initial research rules

- Only bars available at the specified observation cutoff may be supplied. No intraday assumption or same-close execution.
- Strict local extrema use three bars on each side by default. A pivot becomes usable only after the right-hand bars close. Ties and ambiguous outside bars do not produce pivots.
- Consecutive same-kind confirmed pivots retain the more extreme one; alternating low/high/higher-low identifies a possible bullish continuation.
- The prior high is the neckline B. The first close strictly above B, after the pullback pivot is confirmed, is the breakout candidate. A prior close above B disqualifies a fresh breakout, including breaks before confirmation.
- A low below the pullback pivot after that pivot invalidates the setup; equal lows are not invalidations under this initial rule.
- Equal-price target = B + (H - L); equal-ratio target = B * H / L. B is the neckline, not an assumed fill; the observed close is separate.
- Both projections are theoretical scenarios, not probabilities, expected returns or order prices. Do not infer a hit from a price target.
- Caller must verify calendar continuity, corporate actions, consistent price basis, point-in-time data, and universe. No interpolation or cross-stock data.
- A pivot may be confirmed retrospectively within the supplied prefix; historical signals must be recomputed using each historical prefix. A final pivot sequence must never be broadcast backward.
- V96–V101 definitions and scores must be frozen before evaluation. Equal 25% dimension weights and thresholds are proposals, not calibrated win rates. Missing dimensions cannot be silently treated as zero or renormalized.
- Preserve zero additional fees, excluded securities, no LINE changes, no production Neon writes, no trade authorization. V94 acceptance remains independent. No model training or release is approved by this contract.

## Acceptance

Synthetic unit tests first; then separately replay immutable local OHLCV evidence with as-of prefixes, calendar and corporate-action checks. Report sample counts and missing coverage. Only observed passing tests are accepted.
