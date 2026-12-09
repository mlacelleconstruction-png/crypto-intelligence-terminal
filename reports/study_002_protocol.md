# Study 002 — Pre-registered protocol (written and committed BEFORE any study result was computed)

Purpose: test whether any reasonable MEMORY configuration has a tradeable edge, without letting the
search itself manufacture one. Data: the same Binance dataset as report 001 (fingerprint
`9ad99dbe58af65b1`). The final test split stays **sealed** throughout.

## Search space (648 configurations)

Engine runs (features recomputed, neighbours searched):
* Horizon H ∈ {6, 12, 24, 48} bars = 30 min, 1 h, 2 h, 4 h (hold time = H).
* Feature set ∈ {`returns6`, `returns6+context`}. Context (all causal, each z-scored with trailing
  statistics and scaled by `context_weight = 1.0`): volatility regime (log of 1 h vs 24 h realised
  vol), volume z-score, time-of-day (sin, cos), BTC's normalised 30 min return.

Post-hoc, from stored neighbour distances/labels (no new search):
* k ∈ {20, 40, 100}; bandwidth h ∈ {0.5, 1.0, 2.0}; agreement ∈ {0.08, 0.12, 0.16};
* novelty threshold = development-period quantile q ∈ {0.8, 0.9, 1.0 (off)} of mean neighbour
  distance for that engine run.

Fixed: 6-return pattern window, Euclidean distance, Gaussian kernel, pooled memory, embargo
max(6, H) bars, split embargo max(12, H + 6) bars.

## Selection rule (development split only)

Unit of evidence: **long** MATCH signals (the strategy is spot long-only), thinned to at most one
per asset per H bars. Metric: t-statistic of their realised forward returns
(mean / (sd / √n)). Eligible configs need n ≥ 200 thinned signals. The single config with the
highest development t-statistic is selected. Ties → smaller k, then smaller H.

The validation split is touched exactly once, for the selected config.

## Success criteria on validation (selected config only)

* **S1 statistical**: thinned long-MATCH mean realised return > 0 with one-sided t > 1.96.
* **S2 economic**: that mean exceeds the taker round-trip cost of 26 bp. (A maker scenario at
  6 bp is reported as an optimistic upper bound only: it assumes passive fills with no adverse
  selection.)
* **S3 trading**: walk-forward-calibrated backtest has positive net P&L and beats the 95th
  percentile of 20 random-timing runs with the same trade count.

Only if S1–S3 all pass may the sealed test split be proposed for a single confirmation run.

## Calibration (evaluated, not selected on)

Walk-forward calibration refit every 288 bars using only labels known by then (eligible from
`t + H + embargo`): isotonic regression of P(up) and least-squares shrinkage of E[r]. Reported:
Brier score and reliability, raw vs calibrated, on validation.

## Transparency

All 648 configs' validation numbers are published *after* selection, together with the best
validation result, to show how much a validation-picked winner would be inflated by selection.
