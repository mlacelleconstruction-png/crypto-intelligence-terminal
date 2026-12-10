# Study 006 — ORDER FLOW: does order-book imbalance predict short-horizon excess returns?

**Pre-registered 2026-12-10.** This protocol was committed about an hour after the collector-v2 data stream began
and roughly two weeks before its window closes. No statistic relating imbalance to future
prices has ever been computed in this project. Code: `cit/study006.py`; tests:
`tests/test_orderflow.py` (including a synthetic planted-effect check: an effect of about 1 bp is found, noise is not).

## Question

Order-book imbalance is the only information source not yet tested (studies 002–004 used candles only). When resting bids
outweigh resting asks near the price, does that asset beat the cross-section of assets over
the next 1–15 minutes? And is any such effect large enough to trade after costs?

## Data

* The collector-v2 order-book snapshots described in the study 005 protocol: Binance spot, 8 assets, one snapshot
  per asset per minute, 1,000 levels. **Same window and window rule as study 005:**
  * start: the first v2 snapshot (2026-12-10 16:44 UTC);
  * end: the first UTC midnight ≥ 14 days later with ≥ 10,080 snapshots per asset, at the latest
    after 28 days, in which case the result is labelled UNDERPOWERED.
  * Earliest 2026-12-25, latest 2027-01-08.
* Signal: `imbalance_{d}bp = (bid − ask) / (bid + ask)` quote depth within d bp of mid, at the
  snapshot instant. d ∈ {5, 10, 25}.
* Label (evaluation only): ln(mid at the first snapshot of the same asset ≥ h minutes later) −
  ln(mid now), h ∈ {1, 5, 15}. Missing if that snapshot is > 1 minute late (collection gap).
  **Excess** = label − mean label of all assets in the same snapshot round.
* Price is the snapshot **mid**. A trader pays the spread and fees; criterion S2 below deals with that.

### Disclosure
The dashboard has displayed each asset's *mean* imbalance (v1 and v2), and one raw v1 row
(BTC imbalance 0.10) was printed while inspecting the file format. No relation to returns has
been computed or viewed. `status` reports coverage only.

## Splits (by time inside the window)

Development: first 50 %. Validation: next 25 %. Test: last 25 %, **sealed**. 30-minute embargo
between splits. An event belongs to a split only if its label ends inside it.

## Part A — confirmatory (development + validation, no tuning)

* **A1:** long when imbalance_10bp ≥ 0.5, h = 5 min. Mean thinned excess (at most one signal per
  asset per 5 min) > 0. One-sided t-test (normal approximation).
* **A2:** Spearman correlation between imbalance_10bp and 5-min excess over all snapshots,
  computed per UTC day. One-sided t-test across days that the mean correlation is > 0.
* Holm correction at α = 0.05 over {A1, A2}.

## Part B — exploratory search with a single validation look

* Grid: depth {5, 10, 25} × threshold {0.3, 0.5, 0.7} × h {1, 5, 15} × sign {+1 long when bids dominate,
  −1 long when asks dominate (reversal)} = **54 configurations** (long-only, as in spot).
* Statistic: thinned excess mean and t (one signal per asset per h).
* Selection on **development only**: maximum t among configs with ≥ 300 thinned signals; ties go
  to the smaller h. The code asserts that selection sees no validation column.
* Then a single validation look for the selected config. All 54 are reported afterwards, including the
  best-on-validation config, which is labelled **biased**.

## Success criteria (all three before the sealed test may be opened)

* **S1 statistical:** selected config's validation excess t > 1.96.
* **S2 economic:** its validation **raw** mean > round-trip taker cost
  = 2 × (10 bp fee + per-side cost). The per-side cost is the median across assets of study 005's adopted costs if
  study 005 has reported, otherwise 3 bp (→ 26 bp).
* **S3 breadth:** validation excess mean > 0 in ≥ 6 of the 8 assets.

If S1 passes and S2 fails, the conclusion is "real but not tradeable as a taker", the same as study 003.
A maker (limit-order) strategy would need its own simulator with queue and fill modelling. That would be
a new study, not a re-reading of this one.

## Limitations stated in advance

* About two weeks of data in one market regime, December 2026.
* One-minute snapshot cadence. Imbalance effects that decay within seconds are invisible, and so are
  effects that only a co-located trader could capture.
* Mid-price labels: the spread is not earned; S2 charges full taker costs.
* The 8 assets move together, so thinned signals are not fully independent across assets. The
  A2 test is made at the daily level partly for this reason.
