# Study 011 — Pre-registered protocol: does 1-day toxicity still predict volatility on new data?

*Written and committed on 2026-12-11, before the forward data has been downloaded and before any
study 011 code exists.*

## Why
Study 009 found that after a day of unusually one-sided trading (1-day toxicity in the top 10% of
its own previous 30 days), the next hour was more volatile than recent volatility and volume
predict: t 8.9 on development and t 4.9 on validation. That is the most consistent result in this
project. It failed only the pre-registered economic bar: +8.2% extra volatility against the 10%
required.

All of study 009's estimates come from data that five studies had already used. This study tests
the effect, unchanged, on data **no study has seen**: the 82 days after the `history_2y` panel ends.

## Data
* New dataset `forward_2026q4`: Binance spot 5m klines via the public kline endpoint, the same 8
  assets as `history_2y`, fetched once with
  `python -m cit.cli fetch --dataset forward_2026q4 --start 2026-08-19 --end 2026-12-11`.
* **Evaluation range:** bars with open time ≥ 2026-09-20 00:00 UTC (the first bar after
  `history_2y` ends) through the last complete bar before 2026-12-11 00:00 UTC.
* **Warm-up:** bars from 2026-08-19 to 2026-09-19 lie inside `history_2y`'s sealed test split. They
  are used **only as trailing inputs**: the 30-day toxicity percentile needs 8,928 earlier bars. No
  outcome is computed at any bar before 2026-09-20, so nothing about the sealed test period is
  measured. The sealed test split of `history_2y` stays sealed.
* The data fingerprint is recorded in the results. The dataset is fetched once and not re-fetched
  or altered.

## Definitions
Exactly as in `reports/study_009_protocol.md`, using the same code
(`engines/orderflow.toxicity`, `toxicity_pct`, the study 009 controls and outcome):
* `tox_n`, the 30-day percentile `pct_n`, and `D = 1[pct_n ≥ q]`;
* the controls ln rx and ln vx;
* the outcome `y = ln(RV_{t,H} / σ_t)`;
* one observation per asset every H bars (t ≡ 0 mod H); outcomes must lie inside the evaluation
  range;
* OLS with asset intercepts; standard errors clustered by UTC day (CR1);
* the statistic is c, the coefficient on D.

## Hypotheses (fixed now; no search)
* **F1, replication:** n = 288, q = 0.90, H = 12. This is study 009's selected configuration,
  unchanged.
* **F2, economic:** n = 288, q = 0.90, H = 48 (the next 4 hours).
  - Chosen because study 009's grid showed larger effects at longer horizons (+13.1% on
    validation for this cell). That grid was seen before this protocol, so F2 is a hypothesis
    *generated* by study 009 and *tested* here on unseen data.
  - The 1-day horizon (H = 288) is not tested, because 82 days give only about 80 day-clusters and
    roughly 60 high-toxicity observations.

Both tests are one-sided (c > 0), with **Holm correction at family-wise α = 0.05**: the smaller
p-value must be < 0.025, and the other < 0.05.

## Success criteria
* **F1 passes:** c > 0 and significant after Holm. Verdict: *the effect replicates on new data.*
* **F2 passes:** c > 0, significant after Holm, **and** exp(c) − 1 ≥ 10% (point estimate).
  Verdict: *economically meaningful.*
* **If F2 passes:** a separate pre-registered GUARDIAN proposal may be written, for example
  smaller size or no new entries during high 1-day toxicity. **This study changes no risk rule.**
* **If F1 fails:** study 009's effect is recorded as not robust out of sample. Toxicity is set
  aside until study 006's order-book data is analysed.

## Descriptive only (reported, not used for any verdict)
* All 27 study 009 grid cells on the forward data. These are labelled descriptive and not
  corrected for multiple testing.
* For F1 and F2: per-asset c (one asset at a time, with day-clustered standard errors) and the
  control coefficients.

## Commands
`cd backend; python -m cit.study011 run` (run once; refuses a re-run; writes `reports/study_011/`).
