"""GUARDIAN — independent, deterministic risk management with absolute veto authority.

Guardian is pure Python arithmetic over the portfolio state and market data. It never calls an
AI model, and nothing downstream can override a veto: the backtester only opens positions whose
candidate returned an empty reason list. Leverage is unconditionally refused.
"""
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np

from ..config import ExecutionConfig, RiskConfig, StrategyConfig
from ..data.store import Panel


@dataclass
class Candidate:
    t: int
    asset: int
    direction: int
    score: float
    exp_ret: float
    meta: dict = field(default_factory=dict)


@dataclass
class PortfolioView:
    equity: float
    cash: float
    peak_equity: float
    day_start_equity: float
    gross_exposure: float              # open positions marked at close + pending notionals
    n_open: int
    n_pending: int
    busy_assets: set[int]


def _window_valid(panel: Panel, lo: int, hi: int, a: int) -> bool:
    """Same test as `panel.valid[lo:hi, a].all()`, but only on the window (Panel.valid rebuilds the
    whole T x A matrix, which made every check cost ~8 ms on two years of data)."""
    return bool(np.isfinite(panel.open[lo:hi, a]).all() and np.isfinite(panel.high[lo:hi, a]).all()
                and np.isfinite(panel.low[lo:hi, a]).all() and np.isfinite(panel.close[lo:hi, a]).all()
                and np.isfinite(panel.volume[lo:hi, a]).all())


class Guardian:
    name = "GUARDIAN"

    def __init__(self, risk: RiskConfig, execution: ExecutionConfig, strategy: StrategyConfig,
                 lookback_bars: int = 6):
        self.risk, self.exe, self.strat = risk, execution, strategy
        self.lookback = lookback_bars
        self.halted_reason: str | None = None

    def check(self, c: Candidate, notional: float, pv: PortfolioView, panel: Panel, end_bar: int) -> list[str]:
        r, reasons = self.risk, []
        if r.emergency_stop:
            reasons.append("emergency_stop")
        if r.allow_leverage:                       # defensive: config validation already forbids this
            reasons.append("leverage_flag_set_refusing_all")
        if self.halted_reason:
            reasons.append(self.halted_reason)
        elif pv.peak_equity > 0 and (pv.peak_equity - pv.equity) / pv.peak_equity >= r.max_drawdown_frac:
            self.halted_reason = "drawdown_halt"
            reasons.append("drawdown_halt")
        if pv.day_start_equity > 0 and pv.equity <= pv.day_start_equity * (1 - r.max_daily_loss_frac):
            reasons.append("daily_loss_limit")
        if not np.isfinite(c.score) or not np.isfinite(c.exp_ret) or c.direction not in (1, -1):
            reasons.append("invalid_signal")
        if c.direction == -1 and not self.strat.allow_short:
            reasons.append("short_not_allowed")
        if c.asset in pv.busy_assets:
            reasons.append("position_already_open")
        if pv.n_open + pv.n_pending >= self.exe.max_positions:
            reasons.append("max_positions")
        if notional <= 0 or notional > r.max_position_fraction * pv.equity + 1e-9:
            reasons.append("position_size_limit")
        if pv.gross_exposure + notional > r.max_gross_exposure * pv.equity + 1e-9:
            reasons.append("exposure_limit")
        if pv.gross_exposure + notional > pv.equity:
            reasons.append("would_require_leverage")
        if c.direction == 1 and notional * (1 + self.exe.fee_bps / 1e4) > pv.cash:
            reasons.append("insufficient_cash")
        if c.t + 1 + self.strat.hold_bars > end_bar:
            reasons.append("insufficient_time_before_period_end")
        lo = c.t - self.lookback + 1
        if lo < 0 or not _window_valid(panel, lo, c.t + 1, c.asset):
            reasons.append("invalid_or_stale_data")
        else:
            qv = panel.quote_volume[lo:c.t + 1, c.asset]
            if not np.isfinite(qv).all() or qv.sum() < r.min_quote_volume_30m:
                reasons.append("insufficient_liquidity")
        return reasons
