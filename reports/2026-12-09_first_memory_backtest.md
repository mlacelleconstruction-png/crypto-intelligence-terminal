# Research report 001 — First genuine MEMORY backtest

*Run `20261209-035254-e381da4bb626` · config hash `e381da4bb626` · data fingerprint `9ad99dbe58af65b1`*
*Data kind: **HISTORICAL** (Binance spot public klines, fetched 2026-12-09T03:44:31Z)*

## Setup

| Item | Value |
|---|---|
| Assets | BTC, ETH, SOL, XRP, BNB, DOGE, ADA, LINK (USDT pairs) |
| Data | 5m candles, 23,040 bars per asset, 2026-09-20 03:40 → 2026-12-09 03:35 UTC, 0 missing bars |
| Features | 6 consecutive 5m log returns ÷ trailing 288-bar volatility (causal) |
| Label | 30-minute forward log return |
| MEMORY | k=40, Euclidean, w=exp(−d²/h²), h=1.0, novelty 1.40, agreement 0.12, embargo 6 bars, pooled across assets, (asset, 3-bar) de-dup |
| Splits | warm-up 3,456 bars · dev bars 3,456–13,824 · val 13,836–18,432 · **test 18,444–23,040 sealed** |
| Strategy | `memory_match`: long-only MATCH signals with E[r] > round-trip cost (26 bp) |
| Costs | 10 bp fee + 1 bp half-spread + 2 bp slippage per side (spread and slippage are assumptions) |
| Sizing / risk | 10% of equity per position, ≤4 positions, ≤50% gross exposure, SL 80 bp, TP 120 bp, 30-min time exit |
| Runtime | 119,712 MEMORY queries in 35 s; whole run 47 s; leakage audit 0 violations |

## Trading results

| Split | Net P&L | Trades | Win rate | PF | Max DD | P&L before costs | Costs |
|---|---|---|---|---|---|---|---|
| Development | −$506.35 (−5.06%) | 192 | 17.2% | 0.18 | −5.07% | −$20.86 | $485.49 |
| **Validation (OOS)** | **−$216.35 (−2.16%)** | 53 | 20.8% | 0.12 | −2.27% | −$80.24 | $136.11 |

Baselines over the same periods and costs:

| Split | Buy & hold (equal wt) | Naive 30m momentum | Random timing (20 seeds, same trade count) | Strategy percentile vs random |
|---|---|---|---|---|
| Development | −20.59% | −14.66% (590 trades) | mean −$494 | 35th |
| Validation | −20.48% | −15.00% (515 trades, hit drawdown halt) | mean −$149 | 5th |

The strategy lost much less than buy-and-hold only because it was in the market rarely during a
~20% decline. It did **not** beat random entry timing with the same number of trades.

## Signal quality (realised labels joined after the fact)

| Split | MATCH signals | Hit rate | Thinned hit rate (n) | z vs coin flip | Realised edge | Predicted edge |
|---|---|---|---|---|---|---|
| Development | 16,428 | 50.79% | 50.58% (7,880) | 1.04 | +0.09 bp | +10.1 bp |
| Validation | 6,863 | 51.95% | 51.73% (3,402) | 2.02 | +1.24 bp | +9.5 bp |

* Class mix overall: SPLIT 71%, MATCH 19%, NOVEL 10%.
* **Calibration is poor.** Validation quintiles of weighted P(up) 0.34 / 0.44 / 0.49 / 0.54 / 0.64
  realised 0.44 / 0.47 / 0.47 / 0.47 / 0.48 upward. The kernel-weighted frequencies spread far more
  than outcomes do, i.e. the 40-neighbour votes are mostly noise.
* Predicted edge overstates realised edge ~10×. MATCH signals with predicted edge > 26 bp (n=609)
  realised +2.2 bp with a 53.4% hit rate — still an order of magnitude below costs.
* Validation z = 2.0 on the thinned sample is weak evidence at best; it is not significant after
  accounting for the many implicit comparisons (two splits, several statistics).

## Conclusions

1. The pipeline works end-to-end on real data with zero leakage violations and reproducible output
   (two runs with the same config produced identical numbers).
2. With the experimental defaults, MEMORY shows **no economically meaningful edge**: ~0–1 bp per
   30 minutes against 26 bp of round-trip cost. This is the expected result for raw 5m return
   shapes in liquid crypto markets and is reported as-is.
3. The sealed test period was deliberately **not** opened: there is no candidate worth confirming.

## Suggested next research (validation split only; keep test sealed)

* Calibrate P(up) (isotonic on dev, check on val) before using it for sizing or ranking.
* Add context features (volatility regime, volume z-score, time-of-day, BTC co-movement) — the
  current 6-D return shape alone carries almost no information.
* Evaluate longer horizons (1–4 h) where the same costs are a smaller share of typical moves.
* Model maker-fee execution (≈2 bp) as a separate, clearly labelled cost scenario.
* Measure real spreads from live order-book snapshots before trusting the 1 bp assumption.
