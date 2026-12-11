"""Engine registry. Status values are honest: only engines with working code are OPERATIONAL."""
from __future__ import annotations

OPERATIONAL, PARTIAL, NOT_IMPLEMENTED = "OPERATIONAL", "PARTIAL", "NOT_IMPLEMENTED"

ENGINES = [
    {"id": "memory", "name": "MEMORY", "status": OPERATIONAL,
     "role": "Weighted KNN historical pattern recognition (6x5m returns, 30m label, k=40).",
     "implemented": "Causal features (+optional context), walk-forward KD-tree search, Gaussian weights, MATCH/SPLIT/NOVEL, n_eff, walk-forward calibration, leakage audit. Studies 002/003: significant but tiny excess-over-market edge (≈0.5 bp), far below costs; not tradeable alone.",
     "missing": "New information sources (order book, funding) as features; per-regime memories."},
    {"id": "guardian", "name": "GUARDIAN", "status": OPERATIONAL,
     "role": "Deterministic risk vetoes with absolute authority.",
     "implemented": "Emergency stop, drawdown halt, daily loss, exposure, position size, max positions, no leverage, cash, stale/invalid data, liquidity. Vets every PAPER order; emergency stop applies to the live loop on the next bar.",
     "missing": "Size-dependent impact limits; measured-spread cost checks."},
    {"id": "strategy_lab", "name": "STRATEGY LAB", "status": OPERATIONAL,
     "role": "Configurable strategies and automated backtesting.",
     "implemented": "Backtester, memory_match, momentum_30m and momentum_engine strategies, random-timing and buy-and-hold baselines, saved configs, PAPER loop on the identical simulator. Natural-language rule strategies: deterministic parser (cit/nl.py, no LLM) into a causal rule language (cit/rules.py: returns, RSI, trend, volume, volatility, breakout, taker flow, hour, MEMORY), with every phrase and assumed default shown, unknown words blocking the save, leverage/short/real-money/sizing/risk requests refused, and a walk-forward cost filter. Entries and exits are OR-of-AND groups ('or', 'sell when').",
     "missing": "No brackets (AND binds tighter than OR, at most 4 alternatives per clause); long-only; a rule exit cannot extend the maximum hold. Rule strategies run in backtests and the paper loop (pick one in the Paper tab)."},
    {"id": "liquidity", "name": "LIQUIDITY", "status": PARTIAL,
     "role": "Spread, depth, transaction costs, feasibility.",
     "implemented": "Fee/spread/slippage cost model, 30m quote-volume filter. Live 1,000-level order-book snapshots every minute: spread, depth within 5/10/25 bp, imbalance, and the measured cost of $1k/$10k/$100k market orders walked through the book (collector v2, from 2026-12-10 16:44 UTC).",
     "missing": "Study 005 (pre-registered) is collecting until at least 2026-12-25; backtest costs still use the ASSUMED 3 bp per side until it reports."},
    {"id": "radar", "name": "RADAR", "status": OPERATIONAL,
     "role": "Multi-asset opportunity scanning and ranking.",
     "implemented": "Live scan every 5m bar inside the paper loop (engines/radar.py): data health, measured $1k costs from the order book, trend/volatility/volume/taker-flow state, book imbalance, funding and basis, MEMORY calibrated E[r]. Two rankings: opportunity (edge after measured costs; tradeable rows first, with the reason each asset is not tradeable) and activity (how unusual vs the asset's own history; descriptive). Every scan recorded to data/live/radar.",
     "missing": "RADAR is read-only and feeds no strategy. Whether its activity ranking predicts anything is untested (needs weeks of recorded scans and a pre-registered study)."},
    {"id": "momentum", "name": "MOMENTUM", "status": OPERATIONAL,
     "role": "Trend, acceleration, breakout, volume and volatility expansion.",
     "implemented": "Causal vectorised signals (perturbation-tested), momentum_engine strategy with walk-forward cost check, usable in backtests and paper trading. Study 004: 360 configs, no tradeable edge; only ~1 bp short-term relative mean reversion. Long lookbacks (1 and 7 days) and relative strength added; study 008: 120 configs at 8 h – 3 days, no tradeable edge.",
     "missing": "Live ranking view; combination with order-book / funding information."},
    {"id": "order_flow", "name": "ORDER FLOW", "status": PARTIAL,
     "role": "Buy/sell pressure and order-book imbalance.",
     "implemented": "Taker (aggressor) flow features from candles (engines/orderflow.py), tested in study 007 on 2 years: no usable edge (validation t = -0.25; heavy taker buying is followed by ~1 bp under-performance). Book imbalance within 5/10/25 bp recorded every minute; study 006 pre-registered. Toxicity (sum |2B-V| / sum V, 30-day percentile) in study 009: 1-day toxicity predicts higher volatility beyond recent volatility and volume (val t 4.9, +8% next hour, up to +41% next day) but missed the pre-registered 10% bar for the selected configuration. Study 011 confirmed it on 82 unseen days (2026-09-20 to 12-10): +7.7% next-hour volatility (t 4.5) and +16.1% next 4 hours (t 5.6), positive in all 8 assets.",
     "missing": "Study 006 results (window closes 2026-12-25 at the earliest). No order-flow signal is used by any strategy or by GUARDIAN; toxicity is confirmed as a volatility predictor. GUARDIAN veto risk.toxicity_veto is coded but OFF: study 012 failed (its tail-loss measure was capped by stop-losses, so the test was uninformative); a redesigned test needs forward data."},
    {"id": "evolve", "name": "EVOLVE", "status": OPERATIONAL,
     "role": "Performance analysis and validated improvement proposals.",
     "implemented": "Deterministic diagnosis of any backtest run or the paper ledger. Pre-registered improvement cycles (reports/evolve_protocol.md): hash-locked search space limited to allowlisted strategy parameters (never risk, GUARDIAN or costs); search on dev; one validation screen by an independent pipeline recomputation, with alpha spending across all cycles; forward validation on bars newer than the proposal. Proposes only; a person deploys. Cycle 1 (324 memory_match exit/threshold configs): NO_CANDIDATE. Walk-forward optimiser (cit/wfo.py): rolling train/test re-optimisation with cash rule and random-selection, fixed-base, buy-and-hold and hindsight baselines; study 010 (MOMENTUM, 12 months) lost $1,294, 1.8th percentile of random selection.",
     "missing": "No proposal has reached forward validation yet. Research agents (Agents tab) watch and draft; they never propose configs to EVOLVE or act."},
]

EDGES = [("radar", "memory"), ("memory", "strategy_lab"), ("momentum", "strategy_lab"), ("order_flow", "strategy_lab"),
         ("liquidity", "guardian"), ("strategy_lab", "guardian"), ("guardian", "evolve"), ("radar", "momentum"),
         ("radar", "liquidity")]
