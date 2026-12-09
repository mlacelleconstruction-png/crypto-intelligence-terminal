# Study 003 — Results: MEMORY on two years of history, scored as excess over the market

*Protocol: `reports/study_003_protocol.md`, committed as `e545b17` before the data was downloaded.*
*Data kind: **HISTORICAL** — Binance spot 5m, 8 assets × 210,240 bars each, 2024-09-20 → 2026-09-20,
0 missing bars (fingerprint `1dbfcec90a63a405`). Independent of the study 001/002 dataset.*
*Raw outputs: `reports/study_003/` (part_a.json, all_configs.csv, engines.json, selection.json,
validation.json). Calibrated backtest run: `20261209-145308-034b2eecb0e5`.*

| Split | Dates (UTC) |
|---|---|
| Memory warm-up (no evaluation) | 2024-09-20 → 2025-01-07 |
| Development | 2025-01-07 → 2025-12-02 |
| Validation | 2025-12-02 → 2026-04-27 |
| **Test (sealed, untouched)** | 2026-04-27 → 2026-09-20 |

## Verdict

**MEMORY has a real but tiny relative edge, roughly 0.5 bp per signal, about 50× smaller than
trading costs. It is not tradeable. All Part B criteria fail, and the new test split stays sealed.**

## Part A — confirmatory test (no tuning; dev + validation; 30-minute horizon)

| Config | n | Excess mean | Excess t | p (one-sided) | Raw mean | Holm result |
|---|---|---|---|---|---|---|
| A2 study-002 selection (k = 100) | 19,224 | **+0.68 bp** | **3.46** | 0.0003 | +0.51 bp | **pass** |
| A1 spec defaults (k = 40) | 60,921 | +0.20 bp | 1.83 | 0.033 | +0.23 bp | **pass** |

Short MATCH signals (diagnostic) were also slightly right: shorted assets lagged the market by
0.41 bp (A2) and 0.11 bp (A1).

This is the first statistically significant result in the project. When MEMORY says "this asset
looks like past patterns that went up", that asset does tend to beat the other seven over the
next 30 minutes. The effect is under 1 bp, though. A round trip costs 26 bp as a taker and at
least 6 bp as a maker.

*Caveat:* signals were thinned per asset, but signals on different assets at the same moment
are not fully independent, even after removing the market move. The t-statistics may therefore
be somewhat overstated. The conclusion ("present but economically negligible") does not depend
on that.

## Part B — search on development, single validation check

243 configurations: horizons 30 min / 1 h / 2 h × k × bandwidth × novelty × agreement. There
were three neighbour searches of ≈1.09M queries over a memory of up to 1.68M patterns, taking
19–21 minutes each, with **0 leakage violations**.

**Selected on development** (rule: highest dev excess t, n ≥ 300): 1-hour horizon, k = 100,
h = 1.0, agreement 0.12, novelty = dev 90th percentile (1.128). Dev excess +1.23 bp, t = 2.34,
n = 10,809.

**Validation (touched once):**

| Criterion | Result |
|---|---|
| S1 excess t > 1.96 | **fail**: +0.55 bp, t = 1.30, n = 4,140, hit 50.6% |
| S2 raw mean > 26 bp | **fail**: raw −0.40 bp → taker net −26.4 bp (maker upper bound −6.4 bp) |
| S3 calibrated backtest > random p95 | **fail**: 0 trades. The calibrated edge never cleared costs, in dev or validation |

The direction held from development to validation (positive excess) but the strength did not.

## What all 243 configurations show (transparency; not used for selection)

| Horizon | Best dev t | Median dev t | Median val t | Median val excess | Median val raw |
|---|---|---|---|---|---|
| 30 min | 1.87 | 0.79 | 0.24 | +0.03 bp | −0.39 bp |
| 1 h | 2.34 | 0.63 | 0.41 | +0.09 bp | −0.93 bp |
| 2 h | 1.38 | −0.36 | 0.21 | +0.07 bp | −1.15 bp |

* Only 2 of 243 configurations reached t > 1.96 on development. On validation, 9 did and 0 were
  significantly negative.
* Dev and validation t-stats correlate at **0.04** across configurations, essentially none.
  In study 002 the correlation was 0.58, but that came from shared market drift. With drift
  removed, rankings from one period say almost nothing about the next.
* The best configuration *picked on validation* (30 min, k = 100, h = 0.5: t = 2.81, +0.78 bp) had
  a dev t of only 0.98. **Choosing it would be selection bias.**
* The largest validation excess of any configuration was +2.5 bp, still far below 6 bp maker costs.

## Calibration (validation, selected config)

Brier score: raw 0.2535 → walk-forward calibrated **0.2499**. The constant base rate is 0.2498.
As in study 002, calibration correctly removes overconfidence and reduces the probability to
almost no information. Its expected-return estimate stays below costs, so the strategy correctly
takes no trades.

## Conclusions

1. Measured against the market's own move, MEMORY's pattern matching carries a genuine but very
   small cross-sectional signal (Part A, t = 3.5 on 19k signals over 15 months).
2. The signal is about 0.2–0.7 bp per trade. Taker costs are about 26 bp, and even an ideal maker
   pays about 6 bp. **No configuration of MEMORY alone can be traded profitably** at these
   horizons.
3. Tuning does not help: development rankings do not carry over to validation (correlation 0.04).
4. The sealed test split (2026-04-27 → 2026-09-20) remains unused and available.

## Recommended next steps

* Stop tuning MEMORY in isolation. Treat its excess score as one weak input feature.
* Make the signal tradeable without paying the spread on every signal. Options:
  * Market-neutral long/short baskets that hold longer and rebalance rarely.
  * Using the score only to *tilt* positions that another reason already justifies.
* Bring in information MEMORY cannot see: order-book imbalance, funding and open interest, and
  cross-exchange flow (Phase 2 data).
