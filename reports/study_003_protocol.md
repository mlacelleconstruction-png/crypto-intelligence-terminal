# Study 003 — Pre-registered protocol: longer history, excess over market drift

*Written and committed before the new data was downloaded or any result computed.*

## Why
Study 002 found no edge on an 80-day, mostly falling sample, and showed that long signals largely
tracked market drift. This study (a) uses an independent, much longer sample and (b) measures
skill as return **in excess of the market's own move**, so direction cannot pose as skill.

## Data
* Binance spot public klines, 5m, the same 8 assets (BTC ETH SOL XRP BNB DOGE ADA LINK / USDT).
* Window: **2024-09-20 00:00 → 2026-09-20 00:00 UTC (730 days)** — entirely *before* the study
  001/002 dataset. That dataset's sealed test split is not touched by this study.
* Stored as a separate named dataset (`data.dataset = "history_2y"`), validated like before.
* Splits on this window: development 60% (first 25% of it = memory warm-up, no evaluation),
  validation 20%, **new sealed test 20%**, embargo max(12, H + 6) bars.

## Primary statistic: cross-sectional excess return
For a signal on asset *a* at bar *t* with horizon *H*:
`e = y(a,t) − mean over assets b with a known label at t of y(b,t)`.
Unit of evidence: long MATCH signals, thinned to one per asset per H bars; statistic = t-stat of
`e` (mean / (sd/√n)). Raw (non-excess) long returns and short-side MATCH excess are reported as
diagnostics only.

## Part A — confirmatory (no selection)
Two pre-specified configurations evaluated on development + validation combined:
* **A1** spec defaults: H = 6, k = 40, h = 1.0, novelty 1.40, agreement 0.12.
* **A2** study-002 selection: H = 6, k = 100, h = 1.0, novelty 1.6083 (absolute, from study 002),
  agreement 0.12.
Pass: one-sided p < 0.05 after Holm correction over the two tests (i.e. t > 1.96 for the stronger,
t > 1.645 for the weaker, both only if the stronger passes).

## Part B — search, development only (243 configurations)
Feature set `returns6` only (context features showed no benefit in study 002 and triple the cost).
H ∈ {6, 12, 24}; k ∈ {20, 40, 100}; h ∈ {0.5, 1.0, 2.0}; agreement ∈ {0.08, 0.12, 0.16};
novelty = development quantile q ∈ {0.8, 0.9, 1.0 (off)}.
Selection: highest development excess t-stat among configs with n ≥ 300 thinned long signals.
Ties → smaller k, then smaller H. Validation is evaluated once, for that config only.

Success criteria (validation, selected config):
* **S1** excess t > 1.96.
* **S2** raw long mean return > 26 bp (taker round trip). Maker 6 bp reported as an upper bound.
* **S3** walk-forward-calibrated backtest: net P&L > 0 and above the random-timing 95th percentile.

Only if S1–S3 all pass may a single run on the new sealed test split be proposed.

## Engine settings (performance only, results unchanged)
KD-tree rebuild every 576 bars (the fresh-point merge keeps results exact); k searched = 100 and
re-scored post-hoc; embargo max(6, H); pooled memory; (asset, 3-bar) de-duplication.

## Transparency
All 243 configurations' development and validation numbers, and the best-on-validation config
(labelled as selection-biased), are published after the selection is recorded.
