# Study 008 — Results: longer horizons (8 h, 1 day, 3 days) and strategy comparison

*Protocol: `reports/study_008_protocol.md` (commit e240915, written before any code or result).
Code: commit 8f1fdb5. Data: `history_2y`, 8 assets, 5m, fingerprint `1dbfcec90a63a405`.*

## Verdict
**No tradeable edge at 8-hour to 3-day horizons either.** Both confirmatory tests failed. The
configuration selected on development failed validation on S1 and S3. **The test split stays
sealed.**

Splits (embargo 2,880 bars):

| Split | From | To |
|---|---|---|
| Development | 2025-01-07 | 2025-12-01 |
| Validation | 2025-12-12 | 2026-04-26 |
| Test (sealed) | 2026-05-07 | 2026-09-19 |

## Part A — confirmatory (dev + validation, no tuning)

| Test | Signals | Blocks | Block t | Block mean excess | Raw mean | p (one-sided) | Result |
|---|---|---|---|---|---|---|---|
| A1 1-day relative reversal: rel(288) ≤ −1.5, hold 1 day | 162 | 113 | 0.37 | +10.5 bp | +114.2 bp | 0.357 | fail |
| A2 7-day relative momentum: rel(2016) ≥ 1.0, hold 3 days | 153 | 97 | −0.78 | −32.2 bp | −11.8 bp | 0.782 | fail |

## Part B — search and the single validation check
**Selected on development:** trend(288) ≤ −2.0 (reversal), hold 1 day. This means buying an asset
after a 1-day fall of at least 2σ.

| | Development | Validation |
|---|---|---|
| Thinned signals / blocks | 246 / 81 | 109 / 35 |
| Block-clustered excess t | 2.39 | **0.87** |
| Mean excess (per signal) | +8.4 bp | +11.7 bp |
| Per-signal excess t | 0.59 | 0.86 |
| Raw mean | −30.0 bp | +93.8 bp |
| Hit rate | 51% | 55% |

The development selection rested on a block t that the per-signal t (0.59) did not support.

| Criterion | Result |
|---|---|
| S1: validation block t > 1.96 | **fail** (0.87) |
| S2: raw mean > 26 bp | pass (+93.8 bp) — see below |
| S3: backtest net > 0 and > random p95 | **fail** |

**Why S2 passing means nothing here:** the validation period contained sharp sell-offs followed
by rebounds, so buying after any large 1-day fall caught the market's own bounce. The excess over
the market was only +11.7 bp and not significant. On development the same rule's raw mean was
−30 bp.

**S3 backtest** (run `20261210-202133-bcaffdf4fcf6`):
- Settings: hold 288 bars, stop 554 bp, target 831 bp, 26 bp round trip, default sizing and
  GUARDIAN.
- Validation: 97 trades, net **−$268.90** (gross −$21.62, costs $247.29).
- Random-timing 95th percentile: −$108.53; the strategy sat at the 70th percentile. Equal-weight
  buy-and-hold lost $3,280.52 over the same period.
- Development: 75 trades, net −$1,271.58. 7,166 signals were rejected because the walk-forward
  estimate was below costs.
- Most other rejections in both splits were capacity limits: position already open, or maximum
  positions reached.

## What all 120 configurations show (transparency; not used for selection)
- 104 configurations had enough signals to be scored on development and 61 on validation. Most
  3-day and 7-day configurations had too few independent blocks on the shorter validation split.
- The tables use only the 61 configurations scored on both splits.

| Family | Direction | Configs | Best dev t | Median dev t | Median val t | Median val excess | Median val raw |
|---|---|---|---|---|---|---|---|
| trend | continuation | 19 | 1.89 | 0.17 | −0.83 | −5.6 bp | −13.7 bp |
| trend | reversal | 22 | 2.39 | 0.07 | −0.08 | −1.1 bp | −20.0 bp |
| rel | continuation | 5 | 0.72 | 0.15 | −0.44 | −2.7 bp | −6.2 bp |
| rel | reversal | 5 | 1.44 | 0.65 | 1.13 | +8.6 bp | −5.3 bp |
| breakout | continuation | 5 | 1.12 | −0.72 | −0.38 | −4.2 bp | −26.5 bp |
| breakout | reversal | 5 | 1.62 | 0.61 | 0.16 | +0.6 bp | −1.0 bp |

| Horizon | Median dev t | Median val t | Median val excess | Median val raw |
|---|---|---|---|---|
| 8 h | 0.48 | −0.26 | −1.9 bp | −4.3 bp |
| 1 day | 0.02 | −0.29 | −1.8 bp | −16.4 bp |
| 3 days | 0.11 | −0.56 | −4.4 bp | −58.9 bp |

- **Dev and validation disagree:** the correlation of dev t and validation t across configurations
  is −0.10. One configuration exceeded t = 1.96 on development and one on validation, about what
  chance alone produces.
- **Weak pattern, as before:** reversal families are mildly positive on validation and
  continuation families mildly negative. This is the same weak relative mean-reversion found in
  studies 003 and 004, here around +1 to +9 bp at 8 h – 1 day, and not significant.
- **Selection-biased — not usable:** the best configuration on validation was trend(48) ≤ −1.5,
  8-hour hold. It had validation t 2.03 and +7.1 bp excess, but development t only 1.21. Choosing
  it would be selection bias, and its +5.8 bp raw mean is far below the 26 bp cost.

## Part C — fixed strategy comparison (descriptive)
All runs: `history_2y`, today's default costs (26 bp round trip), sizing and GUARDIAN, test sealed.
Development is 2025-01-07 → 2025-12-01 for every run. Validation ends 2026-04-26 and starts on
2025-12-02, 12-03 or 12-04 depending on each strategy's own embargo.

| Strategy | Run | Split | Trades | Net P&L | Gross before costs | Costs | Win rate | Avg hold | Random p95 | Buy-and-hold |
|---|---|---|---|---|---|---|---|---|---|---|
| memory_match (MEMORY, 30 min) | `…42370612531e` | dev | 0 | $0.00 | — | — | — | — | — | −$3,262.18 |
| | | val | 0 | $0.00 | — | — | — | — | — | −$2,414.11 |
| momentum_30m | `…6ae21a04d040` | dev | 551 | −$1,513.23 | −$208.38 | $1,304.85 | 27.0% | 26 min | −$1,217.86 | −$3,262.18 |
| | | val | 692 | −$1,460.22 | +$222.01 | $1,682.23 | 24.9% | 28 min | −$1,478.81 | −$2,414.11 |
| momentum_engine (default: 4 h trend, 1 h hold) | `…8f9c0acf8631` | dev | 0 | $0.00 | — | — | — | — | — | −$3,262.18 |
| | | val | 0 | $0.00 | — | — | — | — | — | −$3,025.57 |
| momentum_engine (study 008 selection) | `…bcaffdf4fcf6` | dev | 75 | −$1,271.58 | −$1,093.13 | $178.45 | 33.3% | 18 h | +$238.94 | −$3,262.18 |
| | | val | 97 | −$268.90 | −$21.62 | $247.29 | 47.4% | 19 h | −$108.53 | −$3,280.52 |

- **MEMORY and the default MOMENTUM engine never traded.** Their walk-forward cost checks
  rejected every opportunity: 121,192 dev and 53,591 val for MEMORY (plus 389 in calibration
  warm-up), and 40,329 dev and 16,825 val for MOMENTUM. With no trades there is no random-timing
  baseline.
- **momentum_30m** (no cost filter) traded about 600 times per split and lost about $1,500 each
  time. Costs were 6–8× the gross result. Its validation loss was slightly better than the
  random-timing 95th percentile, but it still lost money.
- **The long-horizon selection** cost far less in fees, because it held positions for about 19
  hours. It still lost on both splits.
- **The cash comparison:** equal-weight buy-and-hold lost $2,400–$3,300 in both periods (a falling
  market). Every strategy here lost less than holding the coins, but only by sitting in cash: none
  produced a positive return. Staying out of the market is the honest baseline, and nothing has
  beaten it yet.

## Conclusions
1. **Longer horizons don't help.** Lengthening the holding period from 30 minutes to 3 days does
   not create a predictable excess return in trend, relative-strength or breakout signals on these
   8 large coins. The longest horizon (3 days) was the most negative on validation.
2. **Costs were never the only problem.** The idea that edges smaller than costs at 30 minutes
   might grow past costs at 1–3 days is not supported: the excess itself does not grow.
3. **Raw returns mislead at long horizons.** Raw returns at these horizons are dominated by the
   market's own direction in the period (S2 passed on validation, failed on development), which is
   why the excess-over-market metric is the one that decides.
4. **Part C summary:** after costs, every strategy built so far either never trades (its own cost
   check refuses) or loses money. None beats holding cash.
5. **What remains untested:** order-book imbalance (study 006, analysis ≥ 2026-12-25) and measured
   execution costs (study 005).
