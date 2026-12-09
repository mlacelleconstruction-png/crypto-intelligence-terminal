# Progress log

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
