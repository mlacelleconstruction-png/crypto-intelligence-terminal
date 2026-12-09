"""Engine registry. Status values are honest: only engines with working code are OPERATIONAL."""
from __future__ import annotations

OPERATIONAL, PARTIAL, NOT_IMPLEMENTED = "OPERATIONAL", "PARTIAL", "NOT_IMPLEMENTED"

ENGINES = [
    {"id": "memory", "name": "MEMORY", "status": OPERATIONAL,
     "role": "Weighted KNN historical pattern recognition (6x5m returns, 30m label, k=40).",
     "implemented": "Causal features (+optional context), walk-forward KD-tree search, Gaussian weights, MATCH/SPLIT/NOVEL, n_eff, walk-forward calibration, leakage audit. Studies 002/003: significant but tiny excess-over-market edge (≈0.5 bp), far below costs; not tradeable alone.",
     "missing": "Longer history and new information sources; excess-over-drift evaluation; per-regime memories."},
    {"id": "guardian", "name": "GUARDIAN", "status": OPERATIONAL,
     "role": "Deterministic risk vetoes with absolute authority.",
     "implemented": "Emergency stop, drawdown halt, daily loss, exposure, position size, max positions, no leverage, cash, stale/invalid data, liquidity.",
     "missing": "Live paper-trading hook (Phase 2)."},
    {"id": "strategy_lab", "name": "STRATEGY LAB", "status": PARTIAL,
     "role": "Configurable strategies and automated backtesting.",
     "implemented": "Backtester, memory_match strategy, momentum_30m baseline, random-timing and buy-and-hold baselines, saved configs.",
     "missing": "Natural-language strategy creation (Phase 3); parameter sweeps."},
    {"id": "liquidity", "name": "LIQUIDITY", "status": PARTIAL,
     "role": "Spread, depth, transaction costs, feasibility.",
     "implemented": "Fee/spread/slippage cost model (spread & slippage are ASSUMED constants), 30m quote-volume filter.",
     "missing": "Historical order-book spreads and depth; size-dependent impact."},
    {"id": "radar", "name": "RADAR", "status": PARTIAL,
     "role": "Multi-asset opportunity scanning and ranking.",
     "implemented": "Ranks simultaneous MEMORY candidates by expected edge; scanner over stored candles.",
     "missing": "Continuous live scanning (Phase 2)."},
    {"id": "momentum", "name": "MOMENTUM", "status": PARTIAL,
     "role": "Acceleration, volume expansion, breakout detection.",
     "implemented": "Naive 30m momentum used only as a comparison baseline.",
     "missing": "Real momentum/volatility-expansion engine (Phase 2)."},
    {"id": "order_flow", "name": "ORDER FLOW", "status": NOT_IMPLEMENTED,
     "role": "Buy/sell pressure and order-book imbalance.",
     "implemented": "Taker-buy volume is stored with every Binance candle for future use.",
     "missing": "Everything else (Phase 3)."},
    {"id": "evolve", "name": "EVOLVE", "status": NOT_IMPLEMENTED,
     "role": "Performance analysis and validated improvement proposals.",
     "implemented": "Nothing yet. Test-seal log exists to support future validation gates.",
     "missing": "Everything (Phase 3)."},
]

EDGES = [("radar", "memory"), ("memory", "strategy_lab"), ("momentum", "strategy_lab"), ("order_flow", "strategy_lab"),
         ("liquidity", "guardian"), ("strategy_lab", "guardian"), ("guardian", "evolve"), ("radar", "momentum"),
         ("radar", "liquidity")]
