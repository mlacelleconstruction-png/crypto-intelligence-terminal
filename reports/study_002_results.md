# Study 002 — Results: MEMORY parameter, context & calibration study

*Protocol: `reports/study_002_protocol.md`, committed as `5f259f9` before any result existed.*
*Data kind: **HISTORICAL** — same Binance dataset as report 001 (fingerprint `9ad99dbe58af65b1`).*
*Raw outputs: `reports/study_002/` (all_configs.csv, engines.json, selection.json, validation.json,
unconditional_long.json). Runs: `20261209-042816-f4a09a694b8f` (selected, calibrated) and
`20261209-042915-c4c6a56cd141` (spec defaults, calibrated).*

## Verdict

**All three pre-registered criteria fail. The final test split stays sealed.** No MEMORY configuration
in this 648-config space shows a tradeable long edge at 30 min – 4 h horizons on this dataset.

| Criterion | Result |
|---|---|
| S1 statistical (val t > 1.96) | **fail** — mean −1.28 bp, t = −0.61, n = 771 thinned long MATCH signals, hit 49.5% |
| S2 economic (mean > 26 bp taker) | **fail** — net −27.3 bp per trade (maker upper bound: −7.3 bp) |
| S3 trading (calibrated backtest > random p95) | **fail** — 0 trades: calibrated edge never cleared costs |

## Search

* 8 neighbour searches (4 horizons × 2 feature sets), each ≈120k walk-forward queries over a
  ≈184k-vector memory with k = 100; 52–55 s (6-D) and 141–165 s (11-D). 0 leakage violations.
* 648 configurations re-scored from stored neighbour lists (k, bandwidth, novelty quantile,
  agreement). Every configuration met the n ≥ 200 sample rule.

**Selected on development (rule: max dev t):** 30-minute horizon, returns only, k = 100, h = 1.0,
agreement 0.12, novelty = dev 90th percentile of mean distance (1.608). Dev: +0.83 bp, t = 1.06,
n = 2,563. Even the best of 648 development results was not significant on its own.

## What the 648 configurations show (transparency — not used for selection)

| Horizon | Features | Best dev t | Median dev mean | Median val mean | Unconditional long, val |
|---|---|---|---|---|---|
| 30 min | returns | 1.06 | −1.14 bp | −2.26 bp | −3.05 bp |
| 30 min | +context | 0.41 | −0.96 bp | −1.66 bp | −3.05 bp |
| 1 h | returns | −0.75 | −2.02 bp | −6.45 bp | −6.13 bp |
| 1 h | +context | 0.64 | −1.83 bp | −5.62 bp | −6.13 bp |
| 2 h | returns | −1.53 | −5.15 bp | −11.04 bp | −12.78 bp |
| 2 h | +context | −2.48 | −5.70 bp | −9.95 bp | −12.78 bp |
| 4 h | returns | −2.30 | −11.20 bp | −26.73 bp | −25.18 bp |
| 4 h | +context | −1.86 | −10.62 bp | −23.25 bp | −25.18 bp |

* **No configuration** reached t > 1.96 on development or on validation. 509 of 648 were
  significantly *negative* on validation.
* That negativity is mostly **market drift**, not anti-skill: simply being long every H bars lost
  −3 bp (30 min) to −25 bp (4 h) on validation while the 8 coins fell ~20%. "Long MATCH" signals
  track that drift almost one-for-one. *(Exploratory comparison, not pre-registered.)*
* At 30 minutes MEMORY's long signals beat the unconditional long by roughly +0.8 to +1.8 bp — a
  small, consistent but economically irrelevant difference (costs are 26 bp, or ≥ 6 bp as maker).
* Context features (volatility regime, volume, time of day, BTC return) did not help: the median
  t-statistics with and without context are indistinguishable (−2.87 vs −2.88 dev).
* Development and validation t-stats correlate at 0.58 across configs — mostly because both
  periods share the same downward drift, not because a skill persists.
* For reference only: the best configuration **picked on validation** shows t = 1.70 (+2.39 bp,
  n = 1,146) with a development t of just 0.17. Promoting it would be textbook selection bias.

## Calibration

Walk-forward calibration (refit every 288 bars on labels already known) on validation:

| Config | Brier raw | Brier calibrated | Constant base rate* |
|---|---|---|---|
| Selected | 0.2553 | **0.2491** | 0.2490 |
| Spec defaults (report 001) | 0.2594 | **0.2491** | 0.2490 |

\*in-sample constant forecast, an optimistic reference.

Calibration works as intended: it removes MEMORY's overconfidence and lands exactly on the
no-information benchmark — i.e. it correctly learns that the raw P(up) carries almost no signal.
The calibrated E[r] slope shrinks predictions toward zero, so **no candidate cleared the 26 bp
cost hurdle and the calibrated strategy took 0 trades** in validation, versus −$216 (53 trades) for
the uncalibrated spec-default strategy in report 001. Calibration is therefore now recommended as
the default safety layer for any MEMORY-driven strategy.

## Conclusions

1. Weighted-KNN on 30-minute return shapes (with or without simple context) does not predict
   30 min – 4 h crypto returns well enough to trade on this 80-day sample.
2. The infrastructure did its job: leakage-free search, honest selection, calibration that
   prevented a losing strategy from trading, and a test set that remains unspent.
3. Limitations: one 80-day, mostly falling market; long-only evaluation; 8 large-cap coins; no
   order-book data. A different regime could behave differently — the sealed test split and any
   newly downloaded data are the right places to check that, not more tuning on this sample.

## Recommended next steps

* Make `memory.calibration = "walk_forward"` the default for MEMORY strategies.
* Evaluate signals as **excess over unconditional drift** (and allow simulated shorts as a
  research-only diagnostic) so market direction cannot masquerade as skill.
* Move to Phase 2 data: longer history (Binance archives allow years), order-book snapshots, and
  live public feeds — more data and new information sources, not more parameters on this sample.
