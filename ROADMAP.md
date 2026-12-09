# Roadmap

## Phase 1 — Foundation ✅ (2026-12-09)
- [x] Environment inspection, repository, dependencies
- [x] Historical data pipeline with validation (Binance spot, Bybit fallback)
- [x] MEMORY weighted-KNN engine with leakage controls
- [x] Backtesting engine, GUARDIAN, baselines, signal-quality statistics
- [x] Synthetic fixtures and test suite
- [x] First reproducible genuine backtest (validation: −2.16%, no edge — see reports/)
- [x] FastAPI + Next.js command centre showing calculated results

## Phase 1.5 — Research hygiene (next)
- [ ] Probability calibration for MEMORY (isotonic, fit on dev only)
- [ ] Parameter study on the validation split (k, h, thresholds, horizon) with a pre-registered
      selection rule and multiple-testing correction; test stays sealed
- [ ] Context features: volatility regime, volume z-score, time-of-day, BTC beta
- [ ] Cost scenarios: taker vs maker, measured spreads
- [ ] Equity-curve export and HTML research report per run

## Phase 2 — Live public data & paper trading
- [ ] Live 1m/5m candle ingestion (Kraken / Hyperliquid / Binance websockets), stale-data guard
- [ ] Order-book snapshots → real spreads/depth for LIQUIDITY
- [ ] MOMENTUM engine: acceleration, volume expansion, breakout, volatility expansion
- [ ] RADAR continuous multi-asset scanning and ranking
- [ ] Paper-trading loop driven by the same Guardian; paper ledger clearly separated from backtests
- [ ] Additional forecast horizons and strategy comparisons
- [ ] PostgreSQL/Timescale for candles, Redis for events when ingestion runs continuously

## Phase 3 — Research intelligence
- [ ] ORDER FLOW: taker imbalance (already stored), book imbalance, trade-flow toxicity
- [ ] EVOLVE: automated research proposals gated by out-of-sample validation
- [ ] Natural-language strategy creation (text → validated StrategyDoc → mandatory backtest)
- [ ] Automated strategy optimisation with walk-forward validation
- [ ] Specialised AI research agents (asynchronous, never on the decision path)

Live order execution is not on this roadmap. It would require a separate security design,
exchange-key isolation and explicit owner approval.
