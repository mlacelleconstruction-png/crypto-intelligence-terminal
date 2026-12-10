# Study 004 — Pre-registered protocol: MOMENTUM engine

*Written and committed before the engine code was run on any real data.*

## Purpose
Build the MOMENTUM engine (acceleration, volume expansion, breakout, volatility expansion) and
test whether any momentum or reversal signal predicts 30 min – 2 h returns **in excess of the
market's own move**, well enough to cover costs.

## Data and splits
* The 2-year Binance dataset from study 003 (`history_2y`, 8 assets, 5m, 2024-09-20 → 2026-09-20).
* Development 60% (the first 25% of it is warm-up only), validation 20%, sealed test 20%.
* A single embargo of **312 bars** (longest lookback 288 + longest horizon 24) between splits,
  for every configuration. The sealed test split is not touched.

## Signal definitions (asset *a*, bar *t*, information up to the close of *t* only)
`r_t = ln(C_t / C_{t−1})`; `σ_t` = sample std of `r` over bars `t−288 … t−1` (needs all 288).
* **trend(L)** `z_t = (ln C_t − ln C_{t−L}) / (σ_t · √L)`, L ∈ {6, 12, 48}.
* **accel(L)** `z_t(L) − z_{t−L}(L)`: is the move speeding up?
* **breakout(N)** +1 if `C_t > max(High_{t−N … t−1})`, −1 if `C_t < min(Low_{t−N … t−1})`, else 0;
  N ∈ {48, 288}.
* **volume expansion** `vx_t = mean(QuoteVol_{t−5 … t}) / mean(QuoteVol_{t−293 … t−6})`.
* **volatility expansion** `rx_t = std(r_{t−11 … t}) / σ_t`.
* Gates: `none`, `volume` (vx ≥ 1.5) or `volatility` (rx ≥ 1.5).

## Candidates (long-only, as traded)
* Continuation (sign +1): go long when `signal ≥ threshold`. Reversal (sign −1): go long when
  `signal ≤ −threshold`.
* Thresholds: trend / accel ∈ {1.0, 1.5, 2.0}; breakout uses its ±1 value.
* Horizon H ∈ {6, 12, 24} bars.

## Statistic (as in study 003)
Excess return `e = y(a,t) − mean_b y(b,t)` over assets with a known label. Signals are thinned
to one per asset per H bars. The test statistic is the t-stat of the mean `e`. Raw returns are
reported as a diagnostic.

## Part A — confirmatory (no tuning; dev + validation combined)
* **A1** 4-hour trend continuation: trend(48) ≥ 1.5, gate none, H = 12.
* **A2** short-term reversal: trend(6) ≤ −2.0, gate none, H = 6.
Pass: one-sided p < 0.05 with Holm correction over the two tests.

## Part B — search (selection on development only)
Grid: trend and accel: 3 L × 3 thresholds × 3 gates × 3 H × 2 signs = 162 each; breakout:
2 N × 3 gates × 3 H × 2 signs = 36. **360 configurations.**
Selection: highest development excess t with n ≥ 300 thinned signals; ties → smaller H.
Validation is evaluated once, for that configuration only.

## Success criteria (validation, selected configuration)
* **S1** excess t > 1.96.
* **S2** raw mean return > 26 bp taker round trip (6 bp maker reported as an upper bound).
* **S3** backtest of the `momentum_engine` strategy: net P&L > 0 and above the random-timing
  95th percentile. Hold = H bars, same stops/costs/Guardian. A candidate trades only if the
  walk-forward mean raw return of earlier signals of the same configuration (labels already
  known, ≥ 200 of them) exceeds the 26 bp round-trip cost.

The test split may be proposed for a single run only if S1–S3 all pass.

## Causality requirement
The engine must pass a perturbation test: changing any data after bar t leaves every signal
at bars ≤ t unchanged.

## Transparency
All 360 configurations' development and validation numbers are published after selection,
including the best-on-validation configuration labelled as selection-biased.
