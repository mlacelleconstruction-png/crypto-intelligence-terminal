# Study 008 — Pre-registered protocol: longer horizons and strategy comparison

*Written and committed on 2026-12-10, before any study 008 code exists and before any result of
this study is computed.*

## Purpose
Studies 002–004 and 007 found no tradeable edge at 30 min – 4 h. The best signals were about
1 bp of cross-sectional excess against a 26 bp taker round trip. Costs are fixed per trade while
typical moves grow with the holding time, so the cost hurdle is much easier to clear at longer
horizons.

This study asks: **do trend, relative-strength or breakout signals predict 8-hour, 1-day or 3-day
returns in excess of the market's own move, enough to cover costs?**

It also produces a fixed comparison of the existing strategies on one dataset (Part C).

## Data and splits
* The 2-year Binance dataset from study 003 (`history_2y`, 8 assets, 5m, 2024-09-20 → 2026-09-20).
* Development 60% (the first 25% of it is warm-up only), validation 20%, sealed test 20%, from
  `make_splits` as in studies 003/004.
* One embargo of **2,880 bars** between splits for every configuration: the longest lookback
  (2,016) plus the longest horizon (864).
* First usable bar: 2,016 + 288 + 7 = 2,311.
* The sealed test split is not touched.

## Signal definitions (asset *a*, bar *t*, information up to the close of *t* only)
`r_t = ln(C_t / C_{t−1})`; `σ_t` = sample std of `r` over bars `t−288 … t−1` (needs all 288),
exactly as in study 004.

* **trend(L)** — time-series move, as in study 004:
  `z_t = (ln C_t − ln C_{t−L}) / (σ_t · √L)`, L ∈ {48, 288, 2016} (4 h, 1 day, 7 days).
* **rel(L)** — relative strength (new): the asset's L-bar log return minus the mean L-bar log
  return of all assets with a value at *t*, scaled the same way:
  `rel_t = (R_t(a) − mean_b R_t(b)) / (σ_t(a) · √L)`, with `R_t = ln C_t − ln C_{t−L}`.
  L ∈ {48, 288, 2016}. Undefined when fewer than 3 assets have a value.
* **breakout(N)** — as in study 004 (+1 above the prior N-bar high, −1 below the prior N-bar
  low, else 0), N ∈ {288, 2016}.
* No volume or volatility gates: study 004 found they made no difference.

## Candidates (long-only, as traded)
* Continuation (sign +1): go long when `signal ≥ threshold`. Reversal (sign −1): go long when
  `signal ≤ −threshold`.
* Thresholds for trend and rel: {1.0, 1.5, 2.0}. Breakout uses its ±1 value.
* Horizon H ∈ {96, 288, 864} bars (8 hours, 1 day, 3 days).

## Statistic
* **Excess return:** `e = y(a,t) − mean_b y(b,t)`, as in studies 003/004, where
  `y(a,t) = ln C_{t+H} − ln C_t`. The market mean is taken over assets with a known label.
* **Thinning:** signals are thinned to one per asset per H bars (greedy, chronological).
* **Primary statistic — block-clustered t (new):**
  - At long horizons, signals on different assets a few bars apart share most of their holding
    window, so they are not independent.
  - Thinned signals are therefore grouped into non-overlapping calendar blocks of H bars
    (`block = t // H`), and each block's mean excess is taken. The t-statistic is computed over
    those block means.
  - A configuration needs **≥ 30 blocks and ≥ 100 thinned signals** in a split to be scored.
* **Also reported, not used for decisions:** the per-signal t as in study 004, the raw-return
  mean and t, and the hit rate.

## Part A — confirmatory (no tuning; dev + validation combined)
* **A1** — 1-day relative reversal: rel(288) ≤ −1.5, H = 288.
* **A2** — 7-day relative momentum: rel(2016) ≥ 1.0, H = 864.

Pass: one-sided p < 0.05 on the block-clustered t, with Holm correction over the two tests.

## Part B — search (selection on development only)
* **Grid:** 120 configurations.
  - trend: 3 L × 3 thresholds × 3 H × 2 signs = 54.
  - rel: 3 L × 3 thresholds × 3 H × 2 signs = 54.
  - breakout: 2 N × 3 H × 2 signs = 12.
* **Selection:** the highest development block-clustered excess t among scored configurations.
  Ties go to the smaller H, then to the smaller L or N.
* **Validation:** evaluated once, for the selected configuration only.

## Success criteria (validation, selected configuration)
* **S1** — block-clustered excess t > 1.96.
* **S2** — raw mean return > 26 bp taker round trip. The 6 bp maker cost is reported as an upper
  bound only.
* **S3** — backtest of the `momentum_engine` strategy with the selected signal: validation net
  P&L > 0 and above the random-timing 95th percentile. Buy-and-hold is reported alongside.
  - Hold = H bars. Costs, sizing and GUARDIAN are the configuration defaults.
  - Stops and targets scale with the horizon, so they don't cut multi-day holds after a
    30-minute-sized move: stop = 80·√(H/6) bp and target = 120·√(H/6) bp (H = 96: 320/480;
    H = 288: 554/831; H = 864: 960/1440).
  - A candidate trades only if the walk-forward mean raw return of earlier signals of the same
    configuration (labels already known, ≥ 200 of them) exceeds the 26 bp round trip, as in
    study 004.

The test split may be proposed for a single run only if S1–S3 all pass.

## Part C — fixed strategy comparison (descriptive; no selection, no criteria)
One `run_pipeline` backtest per strategy on `history_2y`, development and validation only, test
sealed, with today's default configuration (`config/default.toml`) apart from the strategy:

1. `memory_match` (default MEMORY settings, 30-minute horizon)
2. `momentum_30m`
3. `momentum_engine` with its default settings (trend(48) continuation, 1-hour hold)
4. `momentum_engine` with the study 008 selection (the S3 run)

Each run's own random-timing and buy-and-hold baselines are reported with it. Each strategy keeps
its own split embargo, so split boundaries differ by a few days; the exact dates of every run are
listed. Nothing in Part C is used to choose anything.

## Code changes needed (code defaults must reproduce earlier behaviour)
* `engines/momentum.py`:
  - computes trend for L = 288 and 2016 and breakout for N = 2016 only when asked;
  - adds the `rel` family.
  - The default feature set and every existing signal stay identical.
* `[momentum]` accepts these values. `momentum_engine` and the pipeline get the embargo and warm-up
  the longer lookbacks need. Saved runs must still reproduce exactly.
* Causality tests (perturbing future prices leaves every value at bars ≤ t unchanged) for trend,
  rel and breakout at the new lookbacks.

## Transparency
All 120 configurations' development and validation numbers are published after selection,
including the best-on-validation configuration, labelled as selection-biased.

## Commands
`cd backend; python -m cit.study008 search`, then `python -m cit.study008 validate`, then
`python -m cit.study008 compare`.
