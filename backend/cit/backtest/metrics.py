"""Performance statistics computed only from simulated equity and trade ledgers."""
from __future__ import annotations

import numpy as np
import pandas as pd

from ..data.store import Panel

BARS_PER_YEAR_5M = 365 * 288   # crypto trades 24/7


def drawdown(equity: np.ndarray) -> np.ndarray:
    if len(equity) == 0:
        return equity
    peak = np.maximum.accumulate(equity)
    return (equity - peak) / peak


def _f(x) -> float | None:
    x = float(x)
    return None if not np.isfinite(x) else round(x, 6)


def compute_metrics(equity: np.ndarray, trades: pd.DataFrame, decisions: pd.DataFrame, start_capital: float,
                    bar_minutes: float = 5.0) -> dict:
    end_bal = float(equity[-1]) if len(equity) else start_capital
    rets = np.diff(np.concatenate([[start_capital], equity])) / np.concatenate([[start_capital], equity[:-1]]) \
        if len(equity) else np.array([])
    bars_per_year = 365 * 24 * 60 / bar_minutes
    sd = rets.std(ddof=1) if len(rets) > 1 else np.nan
    downside = rets[rets < 0]
    dsd = np.sqrt((downside ** 2).mean()) if len(downside) else np.nan
    n = len(trades)
    m = {
        "starting_balance": _f(start_capital), "ending_balance": _f(end_bal),
        "net_pnl": _f(end_bal - start_capital), "return_pct": _f((end_bal / start_capital - 1) * 100),
        "max_drawdown_pct": _f(drawdown(equity).min() * 100) if len(equity) else 0.0,
        "sharpe_annualized": _f(rets.mean() / sd * np.sqrt(bars_per_year)) if sd and sd > 0 else None,
        "sortino_annualized": _f(rets.mean() / dsd * np.sqrt(bars_per_year)) if dsd and dsd > 0 else None,
        "total_trades": n, "bars": int(len(equity)),
        "period_days": _f(len(equity) * bar_minutes / 1440),
    }
    if n:
        pnl = trades["net_pnl"].to_numpy()
        wins, losses = pnl[pnl > 0], pnl[pnl <= 0]
        m.update({
            "win_rate_pct": _f(len(wins) / n * 100),
            "profit_factor": _f(wins.sum() / -losses.sum()) if losses.sum() < 0 else None,
            "expectancy_per_trade": _f(pnl.mean()),
            "expectancy_bps_on_notional": _f((trades["net_pnl"] / trades["notional"]).mean() * 1e4),
            "avg_trade_minutes": _f(trades["bars_held"].mean() * bar_minutes),
            "total_fees": _f(trades["fees"].sum()),
            "total_spread_slippage": _f(trades["spread_slippage"].sum()),
            "total_costs": _f(trades["fees"].sum() + trades["spread_slippage"].sum()),
            "gross_pnl_before_costs": _f(trades["gross_pnl"].sum()),
            "exit_reasons": trades["exit_reason"].value_counts().to_dict(),
            "long_trades": int((trades["direction"] == 1).sum()), "short_trades": int((trades["direction"] == -1).sum()),
        })
    else:
        m.update({"win_rate_pct": None, "profit_factor": None, "expectancy_per_trade": None,
                  "expectancy_bps_on_notional": None, "avg_trade_minutes": None, "total_fees": 0.0,
                  "total_spread_slippage": 0.0, "total_costs": 0.0, "gross_pnl_before_costs": 0.0,
                  "exit_reasons": {}, "long_trades": 0, "short_trades": 0})
    if len(decisions):
        rej = decisions[decisions["status"] == "REJECTED"]
        reason_counts: dict[str, int] = {}
        for r in rej["reasons"]:
            for x in str(r).split(";"):
                if x:
                    reason_counts[x] = reason_counts.get(x, 0) + 1
        m.update({"opportunities": int(len(decisions)), "accepted": int((decisions["status"] == "ACCEPTED").sum()),
                  "rejected": int(len(rej)), "rejection_reasons": reason_counts})
    else:
        m.update({"opportunities": 0, "accepted": 0, "rejected": 0, "rejection_reasons": {}})
    return m


def buy_and_hold(panel: Panel, start: int, end: int, capital: float, fee_bps: float, slip_bps) -> dict:
    """Equal-weight buy at the first open, sell at the last close, with entry and exit costs.
    `slip_bps`: spread + slippage per side, one number or one per asset."""
    k = np.asarray(slip_bps, dtype=float) / 1e4
    fee = fee_bps / 1e4
    A = len(panel.assets)
    o = panel.open[start]
    ok = np.isfinite(o)
    alloc = capital / max(ok.sum(), 1)
    qty = np.where(ok, alloc / (o * (1 + k) * (1 + fee)), 0.0)
    cash = capital - np.where(ok, alloc, 0.0).sum()
    closes = pd.DataFrame(panel.close[start:end]).ffill().to_numpy()
    eq = cash + (closes * qty).sum(axis=1)
    final = cash + (closes[-1] * qty * (1 - k) * (1 - fee)).sum()
    eq[-1] = final
    return {"equity": eq, "net_pnl": float(final - capital), "return_pct": float((final / capital - 1) * 100),
            "max_drawdown_pct": float(drawdown(eq).min() * 100), "assets": A}
