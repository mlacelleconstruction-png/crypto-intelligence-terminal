# Study 007 — ORDER FLOW: does taker (aggressor) flow predict excess returns?

**Pre-registered 2026-12-10, committed before any result was computed.** Code: `cit/engines/orderflow.py`,
`cit/study007.py`; tests: `tests/test_takerflow.py`.

## Question

Every 5m Binance candle reports how much quote volume was bought by **takers** (market orders
hitting the ask); the rest was sold by takers. When takers have bought (or sold) unusually
heavily, does that asset beat the cross-section of assets afterwards? And is the effect big enough to trade?
It complements study 006 (resting-book imbalance, live, two weeks of data) with two years of history.

## Data

* `history_2y`: Binance spot 5m, 8 assets (BTC ETH SOL XRP BNB DOGE ADA LINK / USDT),
  2024-09-20 → 2026-09-20, 210,240 bars, fingerprint `1dbfcec90a63a405`. This is the same panel
  as studies 003 and 004. Data-quality check before this protocol: no missing `taker_buy_quote`, never
  above total quote volume, and no zero-volume bars.
* **Splits identical to study 004:** dev | 312-bar embargo | val | 312-bar embargo | test. The **test
  split is sealed** and was never used by any study.

### Disclosure
* Taker-buy volume has never been used by any feature, study or dashboard view in this project.
  The only look at it before this protocol was the data-quality check above.
* **Validation reuse:** the development and validation periods of this panel were already
  used by studies 003 and 004 (on different signals). The validation look here is still a single look for this
  study's selected configuration, but this is the third family of signals evaluated on the same
  validation period. That weakens S1 somewhat, and it is why the sealed test exists.

## Features (exact; all causal: bar t uses bars ≤ t)

* tf_L(t) = 2 · Σ taker_buy_quote[t−L+1..t] / Σ quote_volume[t−L+1..t] − 1, in [−1, 1]. L ∈ {1, 6, 12} bars
  (5 min, 30 min, 1 h).
* z_L(t) = (tf_L(t) − mean of tf_L over t−288..t−1) / std of the same window (the asset's previous 24 h).
* Signal (long only): sign +1 → z_L ≥ threshold (unusual taker **buying**, continuation);
  sign −1 → z_L ≤ −threshold (unusual taker **selling**, reversal).

## Labels and statistic (evaluation only)

* Forward log return over H bars, H ∈ {6, 12, 24} (30 min, 1 h, 2 h). **Excess** = return − the
  cross-sectional mean forward return of all assets with a known label (as in studies 003 and 004).
* Thinned: at most one signal per asset per H bars, chronologically. A signal counts in a split only if
  its label ends inside that split (stricter than study 004, which relied on the embargo).
* Statistic: mean thinned excess in bp, and its t-statistic.

## Part A — confirmatory (development + validation, no tuning)

* **A1, 1 h buy-pressure continuation:** L = 12, z ≥ 2.0, sign +1, H = 12.
* **A2, 5 min sell-burst reversal:** L = 1, z ≤ −2.5, sign −1, H = 6.
* One-sided tests that the mean excess is > 0; Holm correction at α = 0.05.

## Part B — search on development, a single validation look

* Grid: L {1, 6, 12} × threshold {1.5, 2.0, 2.5} × H {6, 12, 24} × sign {+1, −1} = **54 configs**.
* Selection: max development excess t among configs with ≥ 300 thinned development signals; ties go to the smaller H.
  The code asserts that selection sees no validation column.
* All 54 configurations are reported, including the best-on-validation one, which is labelled **biased**.

## Success criteria (all required)

* **S1 statistical:** selected config's validation excess t > 1.96.
* **S2 economic:** its validation **raw** mean > 26 bp (taker round trip at the assumed costs; the
  maker upper bound, 6 bp, is reported as a diagnostic).
* **S3 breadth:** validation excess mean > 0 in ≥ 6 of 8 assets.
* **S4, only if S1–S3 pass:** before the test split may be opened, a `taker_flow` strategy must be
  added and its backtest on validation (GUARDIAN, costs) must be net positive and above the random-timing p95.
  This mirrors study 004's S3. It is not built in advance because candle-based edges have so far been
  ~25× too small for S2.

## Expectations stated in advance

Studies 003 and 004 found real but ~1 bp effects, far below costs, with reversal leaning
positive. The most likely outcome here is the same. A failure of S2 is a result, not a reason to
change thresholds.
