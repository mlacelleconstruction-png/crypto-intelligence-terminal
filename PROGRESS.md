# Progress log

## 2026-12-09 — Phase 1.5: study 002 (calibration, context, horizons)

### Completed
- Pre-registered protocol committed first (`5f259f9`), then:
- Causal context features (vol regime, volume z, time of day, BTC return), walk-forward
  calibration (isotonic P(up), shrunk E[r]), neighbour-matrix export, split embargo ≥ H + L,
  `python -m cit.study search|validate`, Research view in the dashboard (`/api/studies/002`).
- Tests: **38 passed** (+8: context causality, calibration causality, prefix-exact neighbours,
  selection blind to validation, pipeline with context + calibration).
- Study: 648 configs (30 min–4 h, ±context, k, h, novelty, agreement). Selected on dev:
  30 min / returns / k=100 / h=1.0 (dev t = 1.06). Validation: −1.28 bp, t = −0.61.
  **S1, S2, S3 all fail → test split stays sealed.** Full write-up: `reports/study_002_results.md`.
- Calibration brings Brier to the no-information benchmark and stops trading below costs
  (0 trades vs −$216). `memory.calibration = "walk_forward"` is now the default.

### Findings to carry forward
- MEMORY long signals mostly track market drift (validation fell ~20%); at 30 min the excess
  over an unconditional long is ≈ +1–2 bp, far below 6–26 bp costs.
- Context features made no measurable difference.

### Next priorities
1. Evaluate excess-over-drift (and research-only shorts) so market direction cannot pose as skill.
2. Longer history (Binance archives) and order-book snapshots — new data, not more tuning.
3. Phase 2 live public data + paper trading (with calibration and Guardian on by default).

## 2026-12-08 / 09 — Phase 1 delivered

### Completed
- Environment: Windows 11, i5-13420H, 15.6 GB RAM, Python 3.13.9 (numpy 2.4.1, pandas 3.0.0,
  scikit-learn 1.8.0), Git 2.56 (installed via winget), Node v26.14.0 (portable, SHA-256 verified;
  the winget Node MSI was waiting on an admin prompt).
- Data: 80 days × 8 assets × 5m from Binance spot (23,040 bars each, 0 gaps, 0 invalid bars).
- MEMORY engine, GUARDIAN, backtester, baselines, signal-quality evaluation, test-seal log.
- Test suite: **30 passed** (`python -m pytest`, ~10 s).
- First genuine backtest `20261209-035254-e381da4bb626`: validation −2.16% (53 trades), MATCH hit
  rate 51.9%, realised edge ~1 bp vs 26 bp costs. Reproduced exactly on re-run.
- Baseline run from the dashboard `20261209-040236-da4fe76dd0a6` (momentum_30m): validation −15.0%,
  stopped by the Guardian drawdown halt.
- FastAPI service (`/api/*`, `/ws/events`) and Next.js 15 dashboard with 7 views; type-check clean.

### Unresolved issues / caveats
- Spread (1 bp) and slippage (2 bp) are assumptions; no historical order-book data yet.
- MEMORY probabilities are poorly calibrated (see report 001).
- Annualised Sharpe/Sortino from 16-day splits are unstable; read them as descriptive only.
- `winget install OpenJS.NodeJS.LTS` may still complete if the admin prompt is approved; the
  portable Node is what the launch commands use.
- Scanner is a snapshot of the stored dataset, not a live feed (refresh button re-downloads).

### Next priorities
1. Calibration + parameter study on validation only (test stays sealed).
2. Context features and longer horizons.
3. Phase 2 live public data ingestion and paper trading.
