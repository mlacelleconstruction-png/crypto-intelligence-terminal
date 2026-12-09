"""Historical portfolio simulation.

Timing (conservative, no look-ahead):
  * A candidate is produced from information at the CLOSE of bar t.
  * GUARDIAN evaluates it at that moment against the portfolio marked at close t.
  * An approved order fills at the OPEN of bar t+1 (next available price), adverse by
    half-spread + slippage, plus the exchange fee.
  * Exits are checked on every bar from the entry bar on using its high/low:
      stop-loss first if both stop and target are inside the same bar (worst case),
      gap through the stop fills at the (worse) open, target fills exactly at the target,
      time exit at the close of bar entry + hold_bars - 1, forced exit at period end.
  * No leverage: cash must cover a long; total exposure is capped below equity by GUARDIAN.
"""
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
import pandas as pd

from ..config import Config
from ..data.store import Panel
from ..engines.guardian import Candidate, Guardian, PortfolioView


@dataclass
class Position:
    asset: int
    direction: int
    qty: float
    entry_t: int
    entry_px: float
    entry_eff: float
    notional: float
    sl: float
    tp: float
    exit_due_t: int
    entry_fee: float
    entry_slip_cost: float
    meta: dict


@dataclass
class BacktestResult:
    label: str
    start: int
    end: int
    ts: np.ndarray
    equity: np.ndarray
    trades: pd.DataFrame
    decisions: pd.DataFrame
    starting_capital: float
    notes: list[str] = field(default_factory=list)


def run_backtest(panel: Panel, candidates: pd.DataFrame, cfg: Config, start: int, end: int,
                 label: str = "backtest", strategy_rejections: pd.DataFrame | None = None) -> BacktestResult:
    """Simulate bars [start, end). `candidates` needs columns t, asset, direction, score, exp_ret."""
    exe, st = cfg.execution, cfg.strategy
    guardian = Guardian(cfg.risk, exe, st, lookback_bars=cfg.memory.returns_per_vector)
    k = (exe.half_spread_bps + exe.slippage_bps) / 1e4
    fee = exe.fee_bps / 1e4
    cash = exe.starting_capital
    positions: dict[int, Position] = {}
    pending: list[tuple[Candidate, float]] = []
    trades: list[dict] = []
    decisions: list[dict] = []
    equity = np.empty(end - start)
    last_close = np.full(len(panel.assets), np.nan)
    peak = day_start = cash
    cur_day = None

    cands = candidates[(candidates["t"] >= start) & (candidates["t"] < end)] if len(candidates) else candidates
    by_t: dict[int, list] = {}
    for rec in cands.sort_values("score", ascending=False).to_dict("records") if len(cands) else []:
        by_t.setdefault(int(rec["t"]), []).append(rec)

    def close_position(p: Position, t: int, px: float, reason: str):
        nonlocal cash
        eff = px * (1 - p.direction * k)
        out_fee = fee * p.qty * eff
        if p.direction == 1:
            cash += p.qty * eff - out_fee
        else:
            cash -= p.qty * eff + out_fee
        gross = p.direction * p.qty * (px - p.entry_px)
        net = p.direction * p.qty * (eff - p.entry_eff) - p.entry_fee - out_fee
        trades.append({
            "asset": panel.assets[p.asset], "direction": p.direction, "entry_ts": int(panel.ts[p.entry_t]),
            "exit_ts": int(panel.ts[t]), "entry_px": p.entry_px, "exit_px": px, "entry_eff": p.entry_eff,
            "exit_eff": eff, "qty": p.qty, "notional": p.notional, "gross_pnl": gross,
            "fees": p.entry_fee + out_fee, "spread_slippage": p.entry_slip_cost + p.qty * px * k,
            "net_pnl": net, "return_pct": net / p.notional * 100, "bars_held": t - p.entry_t + 1,
            "exit_reason": reason, **{f"sig_{kk}": vv for kk, vv in p.meta.items()},
        })

    for i, t in enumerate(range(start, end)):
        day = int(panel.ts[t] // 86_400_000)
        if day != cur_day:
            cur_day, day_start = day, (equity[i - 1] if i > 0 else cash)

        # 1) fill orders approved at the previous close
        for c, notional in pending:
            px = panel.open[t, c.asset]
            if not np.isfinite(px) or px <= 0:
                decisions.append({"t": c.t, "asset": panel.assets[c.asset], "status": "REJECTED",
                                  "reasons": "no_fill_price", "direction": c.direction, "score": c.score})
                continue
            eff = px * (1 + c.direction * k)
            qty = notional / eff
            in_fee = fee * qty * eff
            cash += -(qty * eff + in_fee) if c.direction == 1 else (qty * eff - in_fee)
            sl = px * (1 - c.direction * st.stop_loss_bps / 1e4)
            tp = px * (1 + c.direction * st.take_profit_bps / 1e4)
            positions[c.asset] = Position(c.asset, c.direction, qty, t, px, eff, notional, sl, tp,
                                          t + st.hold_bars - 1, in_fee, qty * px * k, c.meta)
        pending = []

        # 2) exits on bar t
        for a, p in list(positions.items()):
            o, h, l, c_ = panel.open[t, a], panel.high[t, a], panel.low[t, a], panel.close[t, a]
            if not (np.isfinite(o) and np.isfinite(h) and np.isfinite(l) and np.isfinite(c_)):
                if t == end - 1 and np.isfinite(last_close[a]):
                    close_position(p, t, last_close[a], "PERIOD_END_STALE"); del positions[a]
                continue
            px, reason = None, None
            if p.direction == 1:
                if l <= p.sl:
                    px, reason = min(o, p.sl), "STOP"
                elif h >= p.tp:
                    px, reason = p.tp, "TARGET"
            else:
                if h >= p.sl:
                    px, reason = max(o, p.sl), "STOP"
                elif l <= p.tp:
                    px, reason = p.tp, "TARGET"
            if px is None and t >= p.exit_due_t:
                px, reason = c_, "TIME"
            if px is None and t == end - 1:
                px, reason = c_, "PERIOD_END"
            if px is not None:
                close_position(p, t, px, reason); del positions[a]

        # 3) mark to market at close t
        cl = panel.close[t]
        last_close = np.where(np.isfinite(cl), cl, last_close)
        mtm = sum(p.direction * p.qty * last_close[a] for a, p in positions.items())
        eq = cash + mtm
        equity[i] = eq
        peak = max(peak, eq)

        # 4) decisions at close t
        if t >= end - 1:
            continue
        for rec in by_t.get(t, []):
            c = Candidate(t=t, asset=int(rec["asset"]), direction=int(rec["direction"]), score=float(rec["score"]),
                          exp_ret=float(rec["exp_ret"]),
                          meta={kk: rec[kk] for kk in ("exp_ret", "p_up", "dir_score", "mean_dist", "n_eff", "cls")
                                if kk in rec})
            gross = sum(p.qty * last_close[a] for a, p in positions.items()) + sum(n for _, n in pending)
            pv = PortfolioView(equity=eq, cash=cash - sum(n * (1 + fee) for cc, n in pending if cc.direction == 1),
                               peak_equity=peak, day_start_equity=day_start, gross_exposure=gross,
                               n_open=len(positions), n_pending=len(pending),
                               busy_assets=set(positions) | {cc.asset for cc, _ in pending})
            notional = exe.position_fraction * eq
            reasons = guardian.check(c, notional, pv, panel, end)
            decisions.append({"t": t, "ts": int(panel.ts[t]), "asset": panel.assets[c.asset],
                              "status": "REJECTED" if reasons else "ACCEPTED", "reasons": ";".join(reasons),
                              "direction": c.direction, "score": c.score, "exp_ret": c.exp_ret,
                              "source": "GUARDIAN" if reasons else ""})
            if not reasons:
                pending.append((c, notional))

    if strategy_rejections is not None and len(strategy_rejections):
        sr = strategy_rejections[(strategy_rejections["t"] >= start) & (strategy_rejections["t"] < end)]
        for rec in sr.to_dict("records"):
            decisions.append({"t": int(rec["t"]), "ts": int(panel.ts[int(rec["t"])]),
                              "asset": panel.assets[int(rec["asset"])], "status": "REJECTED",
                              "reasons": rec["reasons"], "direction": int(rec["direction"]),
                              "score": float(rec.get("score", np.nan)), "exp_ret": float(rec["exp_ret"]),
                              "source": "STRATEGY"})
    dec = pd.DataFrame(decisions)
    if len(dec):
        dec = dec.sort_values(["t", "status"]).reset_index(drop=True)
    return BacktestResult(label, start, end, panel.ts[start:end], equity, pd.DataFrame(trades), dec,
                          exe.starting_capital)
