# Study 004 — Results: the MOMENTUM engine

*Protocol: `reports/study_004_protocol.md`, committed as `a6e5c78` before the engine ran on real data.*
*Data kind: **HISTORICAL** — the study 003 dataset (Binance spot 5m, 8 assets, 2024-09-20 → 2026-09-20).*
*Raw outputs: `reports/study_004/` (part_a.json, all_configs.csv, engines.json, selection.json,
validation.json). Backtest run: `20261210-042034-20d10d8497a1`.*

| Split | Dates (UTC) |
|---|---|
| Development (after warm-up) | 2025-01-07 → 2025-12-01 |
| Validation | 2025-12-03 → 2026-04-26 |
| **Test (sealed, untouched)** | 2026-04-28 → 2026-09-19 |

## Verdict

**No momentum or reversal signal clears costs. Part A and all Part B criteria fail, and the test
split stays sealed.** The MOMENTUM engine itself works and is tested, so it is now OPERATIONAL as
a signal source. It is not a tradeable strategy on its own.

## Part A — two textbook ideas, fixed in advance (dev + validation)

| Config | n | Excess mean | Excess t | p (one-sided) | Raw mean | Result |
|---|---|---|---|---|---|---|
| A1 4-hour trend continuation (trend 48 ≥ 1.5, 1 h hold) | 7,897 | −0.19 bp | −0.29 | 0.62 | +0.74 bp | **fail** |
| A2 30-minute reversal (trend 6 ≤ −2, 30 min hold) | 11,007 | +0.66 bp | 0.89 | 0.19 | +2.24 bp | **fail** |

Buying coins that just trended strongly does not beat the other coins. Buying sharp 30-minute
losers is directionally right but not significant.

## Part B — 360 configurations, selection on development only

**Selected:** buy after a **downside breakout** of the previous 4-hour range (close below the
prior 48-bar low) and hold 2 hours. No gate. Dev excess +1.59 bp, t = 2.04, n = 8,293. This was the
only configuration of 360 with dev t > 1.96, which is about what chance alone would produce.

| Criterion | Result |
|---|---|
| S1 excess t > 1.96 | **fail**: +0.85 bp, t = 1.23, n = 3,416, hit 53.0% |
| S2 raw mean > 26 bp | **fail**: raw −1.32 bp → taker net −27.3 bp (maker upper bound −7.3 bp) |
| S3 backtest > random p95 | **fail**: 0 trades. The walk-forward return estimate never exceeded costs (25,080 dev and 8,968 val signals rejected as below costs) |

## What all 360 configurations show (transparency; not used for selection)

| Family | Direction | Best dev t | Median dev t | Median val t | Median val excess | Median val raw |
|---|---|---|---|---|---|---|
| trend | continuation | 1.79 | 0.75 | −0.43 | −0.35 bp | −1.02 bp |
| trend | reversal | 1.80 | 0.75 | 0.88 | +0.58 bp | −0.93 bp |
| accel | continuation | 1.28 | 0.14 | −0.75 | −0.41 bp | −1.36 bp |
| accel | reversal | 1.48 | 0.25 | 0.89 | +0.51 bp | −1.39 bp |
| breakout | continuation | 1.42 | 0.87 | −0.62 | −0.65 bp | −0.96 bp |
| breakout | reversal | 2.04 | 0.47 | 1.08 | +1.12 bp | −0.15 bp |

* **Short-horizon relative mean reversion is the only consistent pattern.** On validation,
  every reversal family is mildly positive and every continuation family mildly negative. The
  size is about +0.5 to +1 bp, the same tiny scale MEMORY found in study 003. This is
  exploratory, not a confirmed result.
* Volume and volatility gates made no difference (median val t: none −0.12, volume −0.03,
  volatility +0.21).
* Dev↔val t correlation across configurations: 0.14. Only 1 configuration reached dev t > 1.96;
  19 reached val t > 1.96. The largest validation excess was +3.0 bp and the largest raw mean
  +10 bp, both below costs.
* The best configuration *picked on validation* (downside breakout, 30-minute hold: t = 2.85,
  +0.97 bp) had dev t 1.31. **Choosing it would be selection bias.**

## What was built

* `engines/momentum.py`: trend, acceleration, breakout, volume expansion and volatility
  expansion, vectorised over all assets. A perturbation test proves no value at bar t depends
  on any later data.
* `momentum_engine` strategy: trades only when the walk-forward mean return of earlier signals of
  the same kind (labels already known, ≥ 200) exceeds round-trip costs. It is usable in
  backtests (`strategy.name = "momentum_engine"`, `[momentum]` settings) and in paper trading
  (`live.strategy = "momentum_engine"`).
* The pipeline skips the MEMORY search for momentum runs. Note: the 2-year backtest still took
  29 minutes. *Correction (2026-12-10):* the cause was not the per-bar loop but GUARDIAN's data
  check rebuilding the full validity matrix on every candidate (~8 ms × 67k momentum_30m
  baseline candidates per split). Fixed; the same run now takes 10.5 s with byte-identical
  results, equity, decisions and trades.

## Conclusions

1. Classic momentum (trend, acceleration, breakouts, with or without volume or volatility
   confirmation) has no tradeable edge on these 8 large coins at 30 min – 2 h horizons.
2. Studies 003 and 004 now agree from two independent methods: what little relative
   predictability exists is short-term mean reversion of about 1 bp, roughly 25× below taker
   costs.
3. Candle-based signals at these horizons look exhausted. The remaining untested information is
   order-book imbalance and funding, which the paper loop is now recording.
