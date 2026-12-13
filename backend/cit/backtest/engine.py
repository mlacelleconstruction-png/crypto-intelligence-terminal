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
  * Signal exits (rule strategies): decided at the close of bar t for positions open then, filled at
    the OPEN of bar t+1 (adverse by half-spread + slippage, plus fee), before that bar's stop/target.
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
    entry_ts: int = 0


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


NO_END = 2 ** 62          # live/paper: no period end


def realized_vol_bps(panel: Panel, t: int, asset: int, lookback: int, min_valid: float) -> float | None:
    """Std (bp) of 5m log returns over the `lookback` returns ending at close t. Uses closes
    t-lookback..t only (causal). None when fewer than `min_valid` of them are finite or sigma is 0."""
    lo = t - lookback
    if lo < 0:
        return None
    c = panel.close[lo:t + 1, asset]
    with np.errstate(invalid="ignore", divide="ignore"):
        r = np.diff(np.log(c))
    r = r[np.isfinite(r)]
    if len(r) < max(2, int(np.ceil(min_valid * lookback))):
        return None
    s = float(np.std(r)) * 1e4
    return s if s > 0 else None


def position_notional(exe, risk, panel: Panel, t: int, asset: int, equity: float) -> float | None:
    """Notional for a new position decided at close t. None = no size can be computed."""
    base = exe.position_fraction * equity
    if exe.sizing == "fixed":
        return base
    sigma = realized_vol_bps(panel, t, asset, exe.vol_lookback_bars, exe.vol_min_valid)
    if sigma is None:
        return None
    mult = min(max(exe.vol_target_bps / sigma, exe.vol_min_mult), exe.vol_max_mult)
    return min(base * mult, risk.max_position_fraction * equity)


class PortfolioSim:
    """One portfolio stepped bar by bar. `run_backtest` drives it over a fixed period; the paper
    trader drives it one completed live bar at a time. Both therefore share exactly the same fill,
    exit, cost and GUARDIAN logic."""

    def __init__(self, cfg: Config, n_assets: int, assets=None):
        self.cfg = cfg
        exe = cfg.execution
        self.guardian = Guardian(cfg.risk, exe, cfg.strategy, lookback_bars=cfg.memory.returns_per_vector)
        # spread + slippage per side, per asset (one value for all under cost_model = assumed)
        self.k = (exe.side_costs_bps(assets) if assets is not None
                  else np.full(n_assets, exe.assumed_side_cost_bps)) / 1e4
        self.fee = exe.fee_bps / 1e4
        self.cash = exe.starting_capital
        self.positions: dict[int, Position] = {}
        self.pending: list[tuple[Candidate, float]] = []
        self.exit_pending: set[int] = set()        # assets to close at the next open (signal exits)
        self.trades: list[dict] = []
        self.decisions: list[dict] = []
        self.last_close = np.full(n_assets, np.nan)
        self.peak = self.day_start = self.last_equity = self.cash
        self.cur_day: int | None = None

    # -- internals ----------------------------------------------------------------------------
    def _close(self, panel: Panel, p: Position, t: int, px: float, reason: str) -> None:
        k, fee = self.k[p.asset], self.fee
        eff = px * (1 - p.direction * k)
        out_fee = fee * p.qty * eff
        if p.direction == 1:
            self.cash += p.qty * eff - out_fee
        else:
            self.cash -= p.qty * eff + out_fee
        gross = p.direction * p.qty * (px - p.entry_px)
        net = p.direction * p.qty * (eff - p.entry_eff) - p.entry_fee - out_fee
        self.trades.append({
            "asset": panel.assets[p.asset], "direction": p.direction, "entry_ts": int(p.entry_ts),
            "exit_ts": int(panel.ts[t]), "entry_px": p.entry_px, "exit_px": px, "entry_eff": p.entry_eff,
            "exit_eff": eff, "qty": p.qty, "notional": p.notional, "gross_pnl": gross,
            "fees": p.entry_fee + out_fee, "spread_slippage": p.entry_slip_cost + p.qty * px * k,
            "net_pnl": net, "return_pct": net / p.notional * 100, "bars_held": t - p.entry_t + 1,
            "exit_reason": reason, **{f"sig_{kk}": vv for kk, vv in p.meta.items()},
        })

    # -- one bar --------------------------------------------------------------------------------
    def step(self, panel: Panel, t: int, cands: list[dict], end: int = NO_END,
             decide: bool = True, exit_assets=()) -> float:
        """Process bar t: fill pending orders at its open, check exits on its range, mark to market
        at its close, then let GUARDIAN judge `cands` (decided at close t). `exit_assets`: assets whose
        exit signal holds at close t; open positions among them close at the next open. Returns equity."""
        st, fee = self.cfg.strategy, self.fee
        day = int(panel.ts[t] // 86_400_000)
        if day != self.cur_day:
            self.cur_day, self.day_start = day, self.last_equity

        # 1) fill orders approved at the previous close
        for c, notional in self.pending:
            px = panel.open[t, c.asset]
            if not np.isfinite(px) or px <= 0:
                self.decisions.append({"t": c.t, "ts": int(panel.ts[c.t]), "asset": panel.assets[c.asset],
                                       "status": "REJECTED", "reasons": "no_fill_price",
                                       "direction": c.direction, "score": c.score, "source": "EXECUTION"})
                continue
            k = self.k[c.asset]
            eff = px * (1 + c.direction * k)
            qty = notional / eff
            in_fee = fee * qty * eff
            self.cash += -(qty * eff + in_fee) if c.direction == 1 else (qty * eff - in_fee)
            sl = px * (1 - c.direction * st.stop_loss_bps / 1e4)
            tp = px * (1 + c.direction * st.take_profit_bps / 1e4)
            self.positions[c.asset] = Position(c.asset, c.direction, qty, t, px, eff, notional, sl, tp,
                                               t + st.hold_bars - 1, in_fee, qty * px * k, c.meta,
                                               int(panel.ts[t]))
        self.pending = []

        # 2a) signal exits decided at the previous close: market exit at this bar's open
        for a in sorted(self.exit_pending):
            p = self.positions.get(a)
            o = panel.open[t, a]
            if p is not None and np.isfinite(o) and o > 0:
                self._close(panel, p, t, o, "RULE"); del self.positions[a]
        self.exit_pending = set()

        # 2b) exits on bar t
        for a, p in list(self.positions.items()):
            o, h, l, c_ = panel.open[t, a], panel.high[t, a], panel.low[t, a], panel.close[t, a]
            if not (np.isfinite(o) and np.isfinite(h) and np.isfinite(l) and np.isfinite(c_)):
                if t == end - 1 and np.isfinite(self.last_close[a]):
                    self._close(panel, p, t, self.last_close[a], "PERIOD_END_STALE"); del self.positions[a]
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
                self._close(panel, p, t, px, reason); del self.positions[a]

        # 3) mark to market at close t
        cl = panel.close[t]
        self.last_close = np.where(np.isfinite(cl), cl, self.last_close)
        eq = self.cash + sum(p.direction * p.qty * self.last_close[a] for a, p in self.positions.items())
        self.last_equity = eq
        self.peak = max(self.peak, eq)

        # 4) decisions at close t
        if not decide or t >= end - 1:
            return eq
        self.exit_pending = {int(a) for a in exit_assets if int(a) in self.positions}
        exe = self.cfg.execution
        for rec in cands:
            c = Candidate(t=t, asset=int(rec["asset"]), direction=int(rec["direction"]), score=float(rec["score"]),
                          exp_ret=float(rec["exp_ret"]),
                          meta={kk: rec[kk] for kk in ("exp_ret", "p_up", "dir_score", "mean_dist", "n_eff", "cls")
                                if kk in rec})
            gross = sum(p.qty * self.last_close[a] for a, p in self.positions.items()) + sum(n for _, n in self.pending)
            pv = PortfolioView(equity=eq, cash=self.cash - sum(n * (1 + fee) for cc, n in self.pending if cc.direction == 1),
                               peak_equity=self.peak, day_start_equity=self.day_start, gross_exposure=gross,
                               n_open=len(self.positions), n_pending=len(self.pending),
                               busy_assets=set(self.positions) | {cc.asset for cc, _ in self.pending})
            notional = position_notional(exe, self.cfg.risk, panel, t, c.asset, eq)
            if notional is None:                       # no volatility estimate: never guess a size
                reasons, source = ["vol_unavailable"], "SIZING"
            else:
                reasons, source = self.guardian.check(c, notional, pv, panel, end), "GUARDIAN"
            self.decisions.append({"t": t, "ts": int(panel.ts[t]), "asset": panel.assets[c.asset],
                                   "status": "REJECTED" if reasons else "ACCEPTED", "reasons": ";".join(reasons),
                                   "direction": c.direction, "score": c.score, "exp_ret": c.exp_ret,
                                   "source": source if reasons else ""})
            if not reasons:
                self.pending.append((c, notional))
        return eq

    # -- persistence (paper trading): bar indices are stored as timestamps ----------------------
    def to_state(self, panel: Panel) -> dict:
        return {
            "cash": self.cash, "peak": self.peak, "day_start": self.day_start, "last_equity": self.last_equity,
            "cur_day": self.cur_day, "last_close": [None if not np.isfinite(x) else float(x) for x in self.last_close],
            "halted_reason": self.guardian.halted_reason, "exit_pending": sorted(self.exit_pending),
            "positions": [{**{kk: (vv.item() if hasattr(vv, "item") else vv) for kk, vv in p.__dict__.items()
                              if kk not in ("entry_t", "exit_due_t")},
                           "exit_due_ts": int(p.entry_ts + (p.exit_due_t - p.entry_t) * panel.step_ms)}
                          for p in self.positions.values()],
            "pending": [{"ts": int(panel.ts[c.t]), "asset": c.asset, "direction": c.direction, "score": c.score,
                         "exp_ret": c.exp_ret, "meta": c.meta, "notional": n} for c, n in self.pending],
        }

    def load_state(self, s: dict, panel: Panel) -> None:
        idx = {int(x): i for i, x in enumerate(panel.ts)}
        self.cash, self.peak, self.day_start = s["cash"], s["peak"], s["day_start"]
        self.last_equity, self.cur_day = s["last_equity"], s["cur_day"]
        self.last_close = np.array([np.nan if x is None else x for x in s["last_close"]], dtype=float)
        self.guardian.halted_reason = s.get("halted_reason")
        self.exit_pending = {int(a) for a in s.get("exit_pending", [])}
        self.positions = {}
        for d in s["positions"]:
            d = dict(d)
            due_ts = d.pop("exit_due_ts")
            et = idx[d["entry_ts"]]
            self.positions[d["asset"]] = Position(entry_t=et, exit_due_t=et + (due_ts - d["entry_ts"]) // panel.step_ms, **d)
        self.pending = [(Candidate(t=idx[d["ts"]], asset=d["asset"], direction=d["direction"], score=d["score"],
                                   exp_ret=d["exp_ret"], meta=d["meta"]), d["notional"]) for d in s["pending"]]


def run_backtest(panel: Panel, candidates: pd.DataFrame, cfg: Config, start: int, end: int,
                 label: str = "backtest", strategy_rejections: pd.DataFrame | None = None,
                 exit_mask: np.ndarray | None = None) -> BacktestResult:
    """Simulate bars [start, end). `candidates` needs columns t, asset, direction, score, exp_ret."""
    sim = PortfolioSim(cfg, len(panel.assets), panel.assets)
    equity = np.empty(end - start)
    cands = candidates[(candidates["t"] >= start) & (candidates["t"] < end)] if len(candidates) else candidates
    by_t: dict[int, list] = {}
    for rec in cands.sort_values("score", ascending=False, kind="stable").to_dict("records") if len(cands) else []:
        by_t.setdefault(int(rec["t"]), []).append(rec)
    for i, t in enumerate(range(start, end)):
        ex = np.nonzero(exit_mask[t])[0] if exit_mask is not None else ()
        equity[i] = sim.step(panel, t, by_t.get(t, []), end, exit_assets=ex)

    decisions = sim.decisions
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
    return BacktestResult(label, start, end, panel.ts[start:end], equity, pd.DataFrame(sim.trades), dec,
                          cfg.execution.starting_capital)
