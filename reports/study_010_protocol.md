# Study 010 — Pre-registered protocol: walk-forward optimisation of the MOMENTUM engine

*Written and committed on 2026-12-10, before the walk-forward engine (`cit/wfo.py`) has been run on
any real data. It has only been run on synthetic test fixtures.*

## Question
Studies 004 and 008 tested *fixed* MOMENTUM configurations chosen once on development. Markets
change, so a fixed choice may go stale.

This study asks: **does re-optimising regularly, using only the recent past, produce profits on
the following unseen month?** It tests the optimiser itself. Every month's result comes from a
configuration chosen without seeing that month, so the stitched record is out-of-sample by
construction.

## Data and range
* `history_2y`, 8 assets, 5m, fingerprint `1dbfcec90a63a405`.
* **Range:** development start to validation end of the study 008 splits (embargo 2,880), that is
  2025-01-07 → 2026-04-26, bars 31,536 … 168,191.
* The sealed test split (from 2026-05-07) is not touched.

### Disclosure
* This range has been used by studies 003, 004 and 007–009. The two families below were tested
  there with fixed configurations and showed no tradeable edge.
* The prior expectation is therefore that the optimiser mostly stays in cash or loses. The study is
  worth running because it is the only honest way to answer "would re-tuning have helped?".

## Procedure (`cit/wfo.py`)
* **Windows:** train W = 25,920 bars (90 days), test S = 8,640 bars (30 days), stepping by S.
  Only full folds are used, which gives 12 folds over this range.
* **Each fold:**
  1. Backtest every configuration on the training window.
  2. Choose the configuration with the highest training net P&L. Ties go to the earliest in grid
     order.
  3. **If no configuration made money in training, hold cash for the test month.**
  4. Trade the choice on the test window.
* Each window starts flat with the configured $10,000 and closes positions at its end. Fold P&Ls
  are summed.
* **Costs, sizing, risk and GUARDIAN** are the configuration defaults (26 bp round trip) and
  cannot be varied.
* **Signal expected returns** are the engine's walk-forward estimates (causal; they use only
  signals whose outcome was known).

## Configuration grid (48, fixed now)
`strategy.name = momentum_engine`, `momentum.gate = none`, `momentum.min_history = 200`:
* `momentum.family` ∈ {trend, rel}
* `momentum.param` ∈ {48, 288} (4 h, 1 day)
* `momentum.sign` ∈ {+1 continuation, −1 reversal}
* `momentum.threshold` ∈ {1.5, 2.0}
* horizon H ∈ {12, 48, 288} (1 h, 4 h, 1 day), with `momentum.horizon_bars = strategy.hold_bars = H`
* Stop and target scaled as in study 008: 80·√(H/6) bp and 120·√(H/6) bp.

Grid order is the nested order above, with H varying fastest.

## Outcomes and baselines (same test windows)
* **Primary:** the stitched walk-forward net P&L over the 12 test months.
* **Fixed base:** today's default `momentum_engine` configuration (trend(48) continuation, 1-hour
  hold).
* **Cash:** $0. **Buy-and-hold:** equal-weight, entry and exit costs included.
* **Random configuration per fold:** 1,000 draws, seed 0. Each draw picks a grid configuration
  uniformly for every fold and sums the test P&Ls.
* **Hindsight best per fold:** the best test result of any configuration. This is an unreachable
  upper bound, reported only to show how much training performance fails to carry over.
* **Diagnostics:** folds in cash, folds positive, total trades, and the median Spearman correlation
  between training and test results across configurations.

## Success criteria
* **S1** — stitched walk-forward net P&L > 0.
* **S2** — stitched walk-forward net P&L above the random-configuration 95th percentile.

Both must pass to call the optimiser useful.
* **If they pass:** the identical procedure, unchanged, may be run once over the sealed test split
  (its training windows taken from the bars before each test month), and the result reported
  whatever it is.
* **If either fails:** re-optimising this engine is recorded as not helping, and nothing is
  deployed or changed.

## Commands
`cd backend; python -m cit.study010 run` (writes `reports/study_010/`).
