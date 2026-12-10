# Study 009 — ORDER FLOW: does trade-flow toxicity predict volatility?

*Pre-registered on 2026-12-10, committed before any study 009 code exists and before any result is
computed.*

## Question
Toxicity measures how **one-sided** aggressive trading is, whatever its direction. VPIN-style
toxicity is known in the market-microstructure literature as a warning of volatility and liquidity
stress rather than of direction. Study 007 already showed that taker-flow *direction* does not
predict excess returns here.

This study asks: **when trading has been unusually one-sided, is the following volatility higher
than recent volatility and volume alone would predict?** A yes would make toxicity a candidate
input for GUARDIAN (for example, skip entries or size down). This study changes no risk rule; any
such use would need its own pre-registered proposal.

## Data
* `history_2y`: Binance spot 5m, 8 assets, 2024-09-20 → 2026-09-20, fingerprint `1dbfcec90a63a405`.
  This is the same panel as studies 003, 004, 007 and 008.
* Splits from `make_splits` as in studies 003/004 (development 60% with the first 25% as warm-up,
  validation 20%, sealed test 20%). The embargo is **8,928 bars**: the 30-day normalisation window
  (8,640) plus the longest horizon (288). The test split is not touched.

### Disclosure
* Taker-buy volume was used by study 007 (signed flow vs excess returns), so its validation period
  has been looked at with this data before. Toxicity magnitude and forward volatility have not been
  computed by any study, view or script in this project.
* This is the fifth study evaluated on the same validation period, which is why the test split
  stays sealed.

## Features (all causal: bar t uses bars ≤ t)
* **Per-bar imbalance:** `|2·B_t − V_t|`, where B is taker-buy quote volume and V is total quote
  volume.
* **Toxicity:** `tox_n(t) = Σ_{t−n+1..t} |2·B − V| / Σ_{t−n+1..t} V`, in [0, 1], with
  n ∈ {12, 48, 288} (1 h, 4 h, 1 day).
* **Normalised toxicity:** `pct_n(t)` = the fraction of the asset's own previous 30 days
  (`tox_n` over t−8640 … t−1, all 8,640 needed) that is strictly below `tox_n(t)`.
* **High toxicity:** `D = 1[pct_n(t) ≥ q]`, with q ∈ {0.80, 0.90, 0.95}.
* **Controls** (the known predictors of volatility), as defined in study 004:
  - `σ_t` = std of 5m log returns over t−288 … t−1;
  - `rx_t` = std(r over t−11 … t) / σ_t (recent volatility);
  - `vx_t` = mean volume over t−5 … t / mean volume over t−293 … t−6 (volume expansion).

## Outcome (evaluation only)
* `y = ln(RV_{t,H} / σ_t)`, where `RV_{t,H} = sqrt(mean of r² over t+1 … t+H)` is realised volatility
  over the next H bars. H ∈ {12, 48, 288} (1 h, 4 h, 1 day).
* **Sample:** for each asset, bars with t ≡ 0 (mod H) inside the split, so one asset's outcomes do
  not overlap. Rows need every feature and the full outcome to be finite and inside the split.

## Model and statistic
* **Model:** OLS pooled over assets with asset intercepts:
  `y = α_asset + β1·ln rx + β2·ln vx + c·D + ε`.
* **Standard errors:** clustered by UTC calendar day (CR1), because assets move together.
* **Primary statistic:** the cluster-robust t of **c**, the extra log-volatility after
  high-toxicity bars beyond what recent volatility and volume predict.

## Part A — confirmatory (no tuning; dev + validation combined)
* **A1:** classic 4-hour VPIN with n = 48, q = 0.90, H = 48.
* Pass: c > 0 with one-sided p < 0.05.

## Part B — search (selection on development only)
* **Grid:** 3 n × 3 q × 3 H = **27 configurations**.
* **Selection:** the highest development t(c). Ties go to the smaller H, then the smaller n.
* **Validation:** evaluated once, for the selected configuration only.

## Success criteria (validation, selected configuration)
* **S1** — t(c) > 1.96.
* **S2** — economically meaningful: exp(c) − 1 ≥ 10%, meaning at least 10% more volatility than
  the controls predict.

There is no trading criterion: this is a volatility forecast, not a directional signal.
* **If S1 and S2 pass:** the sealed test may be proposed for a single confirmation run, followed by
  a separate pre-registered GUARDIAN proposal.
* **If either fails:** toxicity is recorded as not useful beyond recent volatility and volume.

## Causality requirement
A perturbation test: changing any data after bar t leaves `tox_n`, `pct_n`, `rx` and `vx` at bars
≤ t unchanged.

## Transparency
All 27 configurations' development and validation estimates (c, t, exp(c) − 1, n, clusters) are
published after selection, including the best-on-validation configuration, labelled as
selection-biased. The control-only coefficients are reported too.

## Commands
`cd backend; python -m cit.study009 search`, then `python -m cit.study009 validate`.
